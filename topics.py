"""Client profiles, explicit operator ownership and opt-in forum routing."""
import unicodedata
import hashlib
import logging
import json
import re
from core import remember_route, DIRECTIONS


def migrate_topics(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS profiles(
      client_id INTEGER PRIMARY KEY REFERENCES clients(id), display_name TEXT NOT NULL,
      username TEXT NOT NULL DEFAULT '', owner_id INTEGER, version INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS client_topics(
      chat_id INTEGER NOT NULL, client_id INTEGER NOT NULL REFERENCES clients(id),
      thread_id INTEGER, state TEXT NOT NULL CHECK(state IN ('creating','ready','unknown')),
      card_state TEXT NOT NULL DEFAULT 'pending' CHECK(card_state IN ('pending','sending','confirmed','unknown')),
      PRIMARY KEY(chat_id,client_id), UNIQUE(chat_id,thread_id));
    CREATE TABLE IF NOT EXISTS topic_cards(
      chat_id INTEGER NOT NULL, client_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
      last_hash TEXT, PRIMARY KEY(chat_id,client_id), UNIQUE(chat_id,message_id),
      FOREIGN KEY(chat_id,client_id) REFERENCES client_topics(chat_id,client_id));
    CREATE TABLE IF NOT EXISTS topic_card_pins(
      chat_id INTEGER NOT NULL, client_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
      PRIMARY KEY(chat_id,client_id), FOREIGN KEY(chat_id,client_id) REFERENCES topic_cards(chat_id,client_id));
    CREATE TABLE IF NOT EXISTS ownership_events(
      id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id),
      actor_id INTEGER NOT NULL, old_owner INTEGER, new_owner INTEGER,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)
    with db:
        db.execute("INSERT OR IGNORE INTO profiles(client_id,display_name) SELECT id,'Клиент #'||id FROM clients")
        db.execute("UPDATE client_topics SET state='unknown' WHERE state='creating'")
        db.execute("UPDATE client_topics SET card_state='unknown' WHERE card_state='sending'")
        # Legacy adoption only with confirmed create -> card send and exact scoped route.
        db.execute("""INSERT OR IGNORE INTO topic_cards(chat_id,client_id,message_id)
          SELECT t.chat_id,t.client_id,MIN(s.result_id) FROM client_topics t
          JOIN outbox c ON c.method='createForumTopic' AND c.state='confirmed' AND c.target=t.chat_id AND c.result_id=t.thread_id
          JOIN outbox s ON s.update_id=c.update_id AND s.seq=c.seq+1 AND s.method='sendMessage' AND s.state='confirmed' AND s.target=t.chat_id
          JOIN scoped_routes r ON r.chat_id=t.chat_id AND r.thread_id=t.thread_id AND r.client_id=t.client_id AND r.message_id=s.result_id
          WHERE t.state='ready' AND t.card_state='confirmed'
          GROUP BY t.chat_id,t.client_id HAVING COUNT(DISTINCT s.result_id)=1""")


def clean(value, limit):
    return ''.join(c for c in str(value or '') if not unicodedata.category(c).startswith('C')).strip()[:limit]


def save_profile(db, uid, sender):
    name = clean(' '.join(str(sender.get(k) or '') for k in ('first_name','last_name')),120) or f'Клиент #{uid}'
    username = clean(sender.get('username'),64)
    db.execute("""INSERT INTO profiles(client_id,display_name,username) VALUES (?,?,?)
      ON CONFLICT(client_id) DO UPDATE SET display_name=excluded.display_name,username=excluded.username""",
      (uid,name,username))


def supervisor_ids(admins, configured=None):
    if configured is None:
        return set(admins) if len(admins)==1 else set()
    if not set(configured).issubset(admins):
        raise ValueError('Supervisors must be in ADMIN_IDS')
    return set(configured)


def claim(db, client, actor, admins, supervisors, target=None):
    if actor not in admins:
        raise PermissionError('Unauthorized operator')
    target = actor if target is None else target
    if target not in admins or (target != actor and actor not in supervisors):
        raise PermissionError('Assignment not allowed')
    row=db.execute('SELECT owner_id,version FROM profiles WHERE client_id=?',(client,)).fetchone()
    if not row or (row[0] not in (None,actor) and actor not in supervisors):
        raise PermissionError('Client owned by another operator')
    if row[0]==target:
        return
    changed=db.execute('UPDATE profiles SET owner_id=?,version=version+1 WHERE client_id=? AND version=?',(target,client,row[1]))
    if changed.rowcount!=1: raise ValueError('Stale client owner version')
    db.execute('UPDATE deals SET owner_id=?,version=version+1 WHERE client_id=? AND stage NOT IN (\'won\',\'lost\') AND owner_id IS NOT ?',(target,client,target))
    db.execute('INSERT INTO ownership_events(client_id,actor_id,old_owner,new_owner) VALUES (?,?,?,?)',(client,actor,row[0],target))


def sync_deal_owner(db, deal, client):
    db.execute("""UPDATE deals SET owner_id=(SELECT owner_id FROM profiles WHERE client_id=?)
                 WHERE id=? AND owner_id IS NULL""",(client,deal))


def topic_client(db, chat, thread):
    row=db.execute("SELECT client_id FROM client_topics WHERE chat_id=? AND thread_id=? AND state='ready'",(chat,thread)).fetchone()
    return row[0] if row else None


STAGE_LABELS={'new':'Новый','working':'В работе','offered':'Предложение','awaiting_payment':'К оплате','won':'Успешно','lost':'Отказ','deferred':'Отложено'}
DIR_LABELS={v:k for k,v in DIRECTIONS.items()}|{'general':'Общие обращения'}


def card_text(db, uid):
    name,user,owner,source=db.execute('SELECT p.display_name,p.username,p.owner_id,c.source FROM profiles p JOIN clients c ON c.id=p.client_id WHERE c.id=?',(uid,)).fetchone()
    lines=[name]
    if user: lines.append('@'+user)
    if source: lines.append('Источник: '+clean(source,100))
    lines.append('Ответственный: '+('назначен' if owner else 'не назначен'))
    from stable import contact_blocked
    if contact_blocked(db,uid):lines.append('НЕ СВЯЗЫВАТЬСЯ · отказ клиента')
    deals=db.execute("""SELECT d.direction,d.stage,a.action,a.due_date,t.product_name,t.price_rub
      FROM deals d LEFT JOIN deal_next_actions a ON a.deal_id=d.id
      LEFT JOIN deal_terms t ON t.deal_id=d.id
      WHERE d.client_id=? ORDER BY CASE WHEN d.stage IN ('won','lost') THEN 1 ELSE 0 END,d.id DESC LIMIT 9""",(uid,)).fetchall()
    if deals: lines.extend(['','Сделки:'])
    for direction,stage,action,due,product,price in deals[:8]:
        label=clean(product,100) if product else DIR_LABELS.get(direction,direction)
        lines.append('• '+label+' — '+STAGE_LABELS.get(stage,stage)+(f' · {price:,} ₽'.replace(',',' ') if price is not None else ''))
        if action and stage not in ('won','lost'): lines.append('  '+clean(action,120)+' · '+str(due))
    if len(deals)>8: lines.append('Остальные сделки — в CRM.')
    lines.extend(['','Reply — ответ клиенту. /send текст — написать клиенту. /claim — взять клиента.'])
    return '\n'.join(lines)


def card_markup(bot,uid):
    username=getattr(bot,'bot_username','')
    if not getattr(bot,'crm_url',None) or not re.fullmatch(r'[A-Za-z0-9_]{5,32}',username):
        return None
    rows=bot.db.execute("""SELECT id,direction FROM deals WHERE client_id=?
        ORDER BY CASE WHEN stage IN ('won','lost') THEN 1 ELSE 0 END,id DESC LIMIT 3""",(uid,)).fetchall()
    return {'inline_keyboard':[[{'text':'CRM · '+DIR_LABELS.get(direction,direction),
        'url':f'https://t.me/{username}?start=crm_d_{deal}'}] for deal,direction in rows]} if rows else None


def card_digest(body,markup):
    return hashlib.sha256((body+'\n'+json.dumps(markup,sort_keys=True,ensure_ascii=False)).encode()).hexdigest()


def pin_card(bot,uid,mid):
    # A pin is ancillary and never blocks incoming/reply delivery.
    if not getattr(bot,'crm_url',None):return
    db,chat=bot.db,bot.admin_chat
    if db.execute('SELECT 1 FROM topic_card_pins WHERE chat_id=? AND client_id=? AND message_id=?',(chat,uid,mid)).fetchone():return
    try:
        if bot.api('pinChatMessage',chat_id=chat,message_id=mid,disable_notification=True) is not True:
            return
    except Exception as exc:
        logging.warning('Client card pin not confirmed (%s)',type(exc).__name__)
        return
    with db:
        db.execute('INSERT OR REPLACE INTO topic_card_pins VALUES (?,?,?)',(chat,uid,mid))


def refresh_card(bot, uid):
    """Edit only the identified card; never create a second card on failure."""
    if not bot.forum or uid not in bot.testers: return False
    db,chat=bot.db,bot.admin_chat
    row=db.execute("""SELECT c.message_id,c.last_hash FROM topic_cards c
        JOIN client_topics t ON t.chat_id=c.chat_id AND t.client_id=c.client_id
        JOIN scoped_routes r ON r.chat_id=t.chat_id AND r.thread_id=t.thread_id AND r.client_id=t.client_id AND r.message_id=c.message_id
        WHERE c.chat_id=? AND c.client_id=? AND t.state='ready' AND t.card_state='confirmed'""",(chat,uid)).fetchone()
    if not row: return False
    mid,old=row
    body=card_text(db,uid)
    markup=card_markup(bot,uid)
    digest=card_digest(body,markup)
    if digest==old:
        pin_card(bot,uid,mid)
        return True
    try:
        bot.api('editMessageText',chat_id=chat,message_id=mid,text=body,**({'reply_markup':markup} if markup else {}))
    except Exception as exc:
        # Edits are idempotent by message ID; keep old hash so later refresh can retry.
        logging.warning('Client card edit not confirmed (%s)',type(exc).__name__)
        return False
    with db:
        db.execute('UPDATE topic_cards SET last_hash=? WHERE chat_id=? AND client_id=? AND message_id=?',(digest,chat,uid,mid))
    pin_card(bot,uid,mid)
    return True


def refresh_deal_card(bot,deal):
    if not bot.forum:return
    row=bot.db.execute('SELECT client_id FROM deals WHERE id=?',(deal,)).fetchone()
    if row: refresh_card(bot,row[0])


def ensure_topic(bot, uid):
    db,chat=bot.db,bot.admin_chat
    row=db.execute('SELECT thread_id,state,card_state FROM client_topics WHERE chat_id=? AND client_id=?',(chat,uid)).fetchone()
    if row is None:
        db.execute("INSERT INTO client_topics(chat_id,client_id,state) VALUES (?,?,'creating')",(chat,uid))
        db.commit()
        name=db.execute('SELECT display_name FROM profiles WHERE client_id=?',(uid,)).fetchone()[0]
        try:
            result=bot.delivery.send('createForumTopic',chat_id=chat,name=name[:100])
            thread=result.get('message_thread_id')
            if type(thread) is not int or thread<=1:
                raise RuntimeError('Invalid topic identifier')
            with db:
                db.execute("UPDATE client_topics SET thread_id=?,state='ready' WHERE chat_id=? AND client_id=? AND state='creating'",(thread,chat,uid))
        except Exception:
            db.rollback()
            with db:
                db.execute("UPDATE client_topics SET state='unknown' WHERE chat_id=? AND client_id=? AND state='creating'",(chat,uid))
            raise
        row=(thread,'ready','pending')
    thread,state,card=row
    if state!='ready':
        raise RuntimeError('Topic creation requires reconciliation; no automatic retry')
    if card=='pending':
        db.execute("UPDATE client_topics SET card_state='sending' WHERE chat_id=? AND client_id=?",(chat,uid))
        db.commit()
        try:
            text=card_text(db,uid)
            markup=card_markup(bot,uid)
            msg=bot.send(chat,text,message_thread_id=thread,**({'reply_markup':markup} if markup else {}))
            with db:
                remember_route(db,chat,thread,msg['message_id'],uid)
                db.execute('INSERT INTO topic_cards(chat_id,client_id,message_id,last_hash) VALUES (?,?,?,?)',(chat,uid,msg['message_id'],card_digest(text,markup)))
                db.execute("UPDATE client_topics SET card_state='confirmed' WHERE chat_id=? AND client_id=?",(chat,uid))
        except Exception:
            db.rollback()
            with db:
                db.execute("UPDATE client_topics SET card_state='unknown' WHERE chat_id=? AND client_id=?",(chat,uid))
            raise
    return thread


def recover_confirmed_topic(bot,actor,uid):
    """Repair only a uniquely confirmed createForumTopic crash window; no Telegram call."""
    if actor not in bot.supervisors or actor not in bot.admins or not bot.forum or type(uid) is not int or uid not in bot.testers:
        raise PermissionError('Supervisor required')
    db,chat=bot.db,bot.admin_chat
    with db:
        row=db.execute("SELECT thread_id,state,card_state FROM client_topics WHERE chat_id=? AND client_id=?",(chat,uid)).fetchone()
        if row!=(None,'unknown','pending'):raise ValueError('No recoverable topic creation')
        evidence=db.execute("""SELECT o.update_id,o.result_id FROM outbox o JOIN update_context c ON c.update_id=o.update_id
            WHERE c.client_id=? AND c.direction='in' AND c.source_chat=? AND o.method='createForumTopic'
            AND o.target=? AND o.state='confirmed' AND o.result_id>1""",(uid,uid,chat)).fetchall()
        if len(evidence)!=1:raise ValueError('No unique confirmed topic evidence')
        update,thread=evidence[0]
        if db.execute('SELECT 1 FROM client_topics WHERE chat_id=? AND thread_id=?',(chat,thread)).fetchone():
            raise ValueError('Topic already mapped')
        if db.execute('SELECT 1 FROM scoped_routes WHERE chat_id=? AND thread_id=?',(chat,thread)).fetchone():
            raise ValueError('Existing routes need manual investigation')
        if db.execute('SELECT 1 FROM topic_cards WHERE chat_id=? AND client_id=?',(chat,uid)).fetchone():
            raise ValueError('Existing card requires investigation')
        cur=db.execute("UPDATE client_topics SET state='ready',thread_id=? WHERE chat_id=? AND client_id=? AND state='unknown' AND thread_id IS NULL AND card_state='pending'",(thread,chat,uid))
        if cur.rowcount!=1:raise ValueError('Stale topic')
        db.execute('INSERT INTO topic_recovery_events(client_id,chat_id,thread_id,actor_id,evidence_update) VALUES (?,?,?,?,?)',(uid,chat,thread,actor,update))
    return {'ok':True,'thread_id':thread}


def recover_confirmed_card(bot,actor,uid):
    """Adopt only the exact confirmed card immediately following topic creation."""
    if actor not in bot.admins or actor not in bot.supervisors or not bot.forum or type(uid) is not int or uid not in bot.testers:
        raise PermissionError('Supervisor required')
    db,chat=bot.db,bot.admin_chat
    with db:
        row=db.execute("SELECT thread_id,state,card_state FROM client_topics WHERE chat_id=? AND client_id=?",(chat,uid)).fetchone()
        if not row or row[1:]!=('ready','unknown') or not row[0] or row[0]<=1:
            raise ValueError('No recoverable card')
        thread=row[0]
        evidence=db.execute("""SELECT c.update_id,s.result_id FROM outbox c
            JOIN update_context u ON u.update_id=c.update_id
            JOIN outbox s ON s.update_id=c.update_id AND s.seq=c.seq+1
            WHERE u.client_id=? AND u.direction='in' AND u.source_chat=?
            AND c.method='createForumTopic' AND c.state='confirmed' AND c.target=? AND c.result_id=?
            AND s.method='sendMessage' AND s.state='confirmed' AND s.target=? AND s.result_id>0""",
            (uid,uid,chat,thread,chat)).fetchall()
        if len(evidence)!=1:raise ValueError('No unique confirmed card evidence')
        update,mid=evidence[0]
        if db.execute('SELECT 1 FROM topic_cards WHERE chat_id=? AND (client_id=? OR message_id=?)',(chat,uid,mid)).fetchone():
            raise ValueError('Card already mapped')
        routes=db.execute('SELECT thread_id,client_id FROM scoped_routes WHERE chat_id=? AND message_id=?',(chat,mid)).fetchall()
        if routes and routes!=[(thread,uid)]:raise ValueError('Conflicting routes')
        remember_route(db,chat,thread,mid,uid)
        db.execute('INSERT INTO topic_cards(chat_id,client_id,message_id) VALUES (?,?,?)',(chat,uid,mid))
        cur=db.execute("UPDATE client_topics SET card_state='confirmed' WHERE chat_id=? AND client_id=? AND thread_id=? AND state='ready' AND card_state='unknown'",(chat,uid,thread))
        if cur.rowcount!=1:raise ValueError('Stale card state')
        db.execute('INSERT INTO card_recovery_events(client_id,chat_id,thread_id,message_id,actor_id,evidence_update) VALUES (?,?,?,?,?,?)',(uid,chat,thread,mid,actor,update))
    return {'ok':True,'message_id':mid}
