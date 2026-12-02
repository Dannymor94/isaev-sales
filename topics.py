"""Client profiles, explicit operator ownership and opt-in forum routing."""
import unicodedata
from core import remember_route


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
    CREATE TABLE IF NOT EXISTS ownership_events(
      id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id),
      actor_id INTEGER NOT NULL, old_owner INTEGER, new_owner INTEGER,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)
    with db:
        db.execute("INSERT OR IGNORE INTO profiles(client_id,display_name) SELECT id,'Клиент #'||id FROM clients")
        db.execute("UPDATE client_topics SET state='unknown' WHERE state='creating'")
        db.execute("UPDATE client_topics SET card_state='unknown' WHERE card_state='sending'")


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


def ensure_topic(bot, uid):
    db,chat=bot.db,bot.admin_chat
    row=db.execute('SELECT thread_id,state,card_state FROM client_topics WHERE chat_id=? AND client_id=?',(chat,uid)).fetchone()
    if row is None:
        db.execute("INSERT INTO client_topics(chat_id,client_id,state) VALUES (?,?,'creating')",(chat,uid))
        db.commit()
        name=db.execute('SELECT display_name FROM profiles WHERE client_id=?',(uid,)).fetchone()[0]
        try:
            result=bot.delivery.send('createForumTopic',chat_id=chat,name=f'{name[:80]} · #{uid}')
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
            name,user,source=db.execute('SELECT p.display_name,p.username,c.source FROM profiles p JOIN clients c ON c.id=p.client_id WHERE c.id=?',(uid,)).fetchone()
            text=f'{name}\nКлиент #{uid}\n'+(f'@{user}\n' if user else '')+f'Источник: {source or "не указан"}\nReply — отправить ответ. /claim — взять клиента.'
            msg=bot.send(chat,text,message_thread_id=thread)
            with db:
                remember_route(db,chat,thread,msg['message_id'],uid)
                db.execute("UPDATE client_topics SET card_state='confirmed' WHERE chat_id=? AND client_id=?",(chat,uid))
        except Exception:
            db.rollback()
            with db:
                db.execute("UPDATE client_topics SET card_state='unknown' WHERE chat_id=? AND client_id=?",(chat,uid))
            raise
    return thread
