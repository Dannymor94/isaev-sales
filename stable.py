"""Manual sales workspace: pending replies and supervisor reconciliation.
No automatic messages or retries. Existing business tables remain authoritative.
"""
from datetime import datetime, timezone, timedelta
import logging


def migrate_stable(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS contact_restrictions(client_id INTEGER PRIMARY KEY, blocked INTEGER NOT NULL CHECK(blocked IN (0,1)), actor_id INTEGER NOT NULL, changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS contact_restriction_events(id INTEGER PRIMARY KEY,client_id INTEGER NOT NULL,blocked INTEGER NOT NULL,actor_id INTEGER NOT NULL,reason TEXT NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS card_recovery_events(id INTEGER PRIMARY KEY,client_id INTEGER NOT NULL,chat_id INTEGER NOT NULL,thread_id INTEGER NOT NULL,message_id INTEGER NOT NULL,actor_id INTEGER NOT NULL,evidence_update INTEGER NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS topic_recovery_events(id INTEGER PRIMARY KEY,client_id INTEGER NOT NULL,chat_id INTEGER NOT NULL,thread_id INTEGER NOT NULL,actor_id INTEGER NOT NULL,evidence_update INTEGER NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS followup_drafts(
      deal_id INTEGER PRIMARY KEY REFERENCES deals(id), text TEXT NOT NULL, due_at TEXT NOT NULL,
      actor_id INTEGER NOT NULL, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS followup_events(
      id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL REFERENCES deals(id), actor_id INTEGER NOT NULL,
      kind TEXT NOT NULL CHECK(kind IN ('saved','sent_recorded','cancelled')), due_at TEXT,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS operator_preferences(
      actor_id INTEGER PRIMARY KEY, signature TEXT NOT NULL DEFAULT '', reminders INTEGER NOT NULL DEFAULT 0 CHECK(reminders IN (0,1)));
    CREATE TABLE IF NOT EXISTS staff_reminders(
      actor_id INTEGER NOT NULL, business_date TEXT NOT NULL,
      state TEXT NOT NULL CHECK(state IN ('sending','confirmed','unknown')),
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(actor_id,business_date));
    CREATE TABLE IF NOT EXISTS reply_queue(
      client_id INTEGER PRIMARY KEY REFERENCES clients(id),
      update_id INTEGER NOT NULL REFERENCES inbox(update_id),
      chat_id INTEGER NOT NULL, thread_id INTEGER, message_id INTEGER,
      waiting_since TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      last_received TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS reply_reviews(
      update_id INTEGER PRIMARY KEY REFERENCES inbox(update_id), client_id INTEGER NOT NULL,
      actor_id INTEGER NOT NULL, note TEXT NOT NULL, reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS update_context(
      update_id INTEGER PRIMARY KEY REFERENCES inbox(update_id),
      client_id INTEGER NOT NULL, source_chat INTEGER NOT NULL,
      source_message INTEGER NOT NULL, direction TEXT NOT NULL CHECK(direction IN ('in','out')));
    CREATE TABLE IF NOT EXISTS incident_reviews(
      update_id INTEGER PRIMARY KEY REFERENCES inbox(update_id),
      actor_id INTEGER NOT NULL, note TEXT NOT NULL,
      reviewed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)
    with db:
        db.execute("UPDATE staff_reminders SET state='unknown' WHERE state='sending'")
        for (uid,) in db.execute("SELECT target_id FROM invitations WHERE state='declined' AND NOT EXISTS(SELECT 1 FROM contact_restrictions WHERE client_id=target_id)").fetchall():
            set_contact(db,uid,0,True,'legacy_invitation_declined')
        # Clean tasks created under earlier candidates while contact was blocked.
        for uid,actor in db.execute('SELECT client_id,actor_id FROM contact_restrictions WHERE blocked=1').fetchall():
            cancel_contact_tasks(db,uid,actor)


def contact_blocked(db,client):
    row=db.execute('SELECT blocked FROM contact_restrictions WHERE client_id=?',(client,)).fetchone()
    return bool(row and row[0])


def set_contact(db,client,actor,blocked,reason):
    if type(blocked) is not bool or (not blocked and actor!=client):
        raise PermissionError('Only client can resume contact')
    if contact_blocked(db,client)==blocked:return
    db.execute("""INSERT INTO contact_restrictions(client_id,blocked,actor_id) VALUES (?,?,?)
      ON CONFLICT(client_id) DO UPDATE SET blocked=excluded.blocked,actor_id=excluded.actor_id,changed_at=CURRENT_TIMESTAMP""",(client,int(blocked),actor))
    db.execute('INSERT INTO contact_restriction_events(client_id,blocked,actor_id,reason) VALUES (?,?,?,?)',(client,int(blocked),actor,reason))
    if blocked:
        # Keep the pre-bot record terminal for outreach even after /resume.
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='prospects'").fetchone():
            cur=db.execute("UPDATE prospects SET permission='declined',version=version+1 WHERE target_id=? AND permission!='declined'",(client,))
            if cur.rowcount:
                db.execute("INSERT INTO prospect_events(target_id,actor_id,kind,note) VALUES (?,?,'declined',?)",(client,actor,reason))
        # A refusal terminates old contact work, even after a later explicit resume.
        waiting=db.execute('SELECT update_id FROM reply_queue WHERE client_id=?',(client,)).fetchone()
        if waiting:
            db.execute("INSERT OR IGNORE INTO reply_reviews(update_id,client_id,actor_id,note) VALUES (?,?,?,'Контакт прекращён по просьбе клиента')",(waiting[0],client,actor))
            db.execute('DELETE FROM reply_queue WHERE client_id=?',(client,))
        for iid, in db.execute("SELECT id FROM invitations WHERE target_id=? AND state IN ('prepared','sent')",(client,)).fetchall():
            db.execute("UPDATE invitations SET state='declined',version=version+1 WHERE id=?",(iid,))
            db.execute("INSERT INTO invitation_events(invitation_id,state,actor_id) VALUES (?,'declined',?)",(iid,actor))
        for deal,due in db.execute('SELECT f.deal_id,f.due_at FROM followup_drafts f JOIN deals d ON d.id=f.deal_id WHERE d.client_id=?',(client,)).fetchall():
            db.execute("INSERT INTO followup_events(deal_id,actor_id,kind,due_at) VALUES (?,?,'cancelled',?)",(deal,actor,due))
            db.execute('DELETE FROM followup_drafts WHERE deal_id=?',(deal,))
            db.execute('UPDATE deals SET version=version+1 WHERE id=?',(deal,))
        cancel_contact_tasks(db,client,actor)
    db.execute('UPDATE profiles SET version=version+1 WHERE client_id=?',(client,))


def cancel_contact_tasks(db,client,actor):
    # All current next actions are untyped contact work; require a new explicit
    # action after resume. Financial records and agreed terms are untouched.
    for (deal,) in db.execute('SELECT a.deal_id FROM deal_next_actions a JOIN deals d ON d.id=a.deal_id WHERE d.client_id=?',(client,)).fetchall():
        db.execute('DELETE FROM deal_next_actions WHERE deal_id=?',(deal,))
        db.execute("INSERT INTO next_action_events(deal_id,action,due_date,actor_id) VALUES (?,'','',?)",(deal,actor))
        db.execute('UPDATE deals SET version=version+1 WHERE id=?',(deal,))


def stop_contact(bot,actor,client,profile_version):
    if actor not in bot.admins or type(client) is not int or client not in bot.testers or type(profile_version) is not int:
        raise PermissionError('Contact not accessible')
    with bot.db:
        row=bot.db.execute('SELECT owner_id,version FROM profiles WHERE client_id=?',(client,)).fetchone()
        if not row or (actor not in bot.supervisors and row[0]!=actor):raise PermissionError('Contact not accessible')
        if row[1]!=profile_version:raise ValueError('Stale profile')
        set_contact(bot.db,client,actor,True,'operator_recorded_refusal')
    return {'ok':True}


def remember_context(db, update, client, chat, mid, direction):
    db.execute('INSERT OR IGNORE INTO update_context VALUES (?,?,?,?,?)',(update,client,chat,mid,direction))


def expect_reply(db, client, update, chat):
    db.execute("""INSERT INTO reply_queue(client_id,update_id,chat_id) VALUES (?,?,?)
      ON CONFLICT(client_id) DO UPDATE SET update_id=excluded.update_id,
      chat_id=excluded.chat_id,thread_id=NULL,message_id=NULL,
      last_received=CURRENT_TIMESTAMP""",(client,update,chat))


def link_reply(db, client, update, thread, mid):
    db.execute('UPDATE reply_queue SET thread_id=?,message_id=? WHERE client_id=? AND update_id=?',(thread,mid,client,update))


def answered(db, client, chat, thread, ref):
    # A reply to an old message or a client card must not hide a newer enquiry.
    db.execute('DELETE FROM reply_queue WHERE client_id=? AND chat_id=? AND thread_id=? AND message_id=?',(client,chat,thread,ref))


def outbound_unresolved(bot,client):
    return bool(bot.db.execute("""SELECT 1 FROM outbox o LEFT JOIN update_context c ON c.update_id=o.update_id
      LEFT JOIN incident_reviews r ON r.update_id=o.update_id
      WHERE (c.update_id IS NULL OR (c.client_id=? AND c.direction='out'))
      AND o.target=? AND o.method IN ('sendMessage','copyMessage')
      AND o.state IN ('sending','unknown') AND r.update_id IS NULL LIMIT 1""",(client,client)).fetchone())


def queue(bot, actor):
    if actor not in bot.admins: raise PermissionError('Unauthorized operator')
    supervisor=actor in bot.supervisors
    records=[]
    total=0
    for uid,name,owner,chat,thread,mid,waiting,last,update in bot.db.execute("""SELECT q.client_id,p.display_name,p.owner_id,q.chat_id,q.thread_id,q.message_id,q.waiting_since,q.last_received,q.update_id
       FROM reply_queue q JOIN profiles p ON p.client_id=q.client_id ORDER BY q.waiting_since,q.client_id"""):
        if uid not in bot.testers or contact_blocked(bot.db,uid) or (not supervisor and owner!=actor):continue
        total+=1
        if len(records)>=500:continue
        url=None
        if bot.forum and chat==bot.admin_chat and str(chat).startswith('-100'):
            row=bot.db.execute("SELECT thread_id FROM client_topics WHERE chat_id=? AND client_id=? AND state='ready'",(chat,uid)).fetchone()
            if row:url=f'https://t.me/c/{str(chat)[4:]}/{row[0]}'
        elapsed=max(0,int((datetime.now(timezone.utc)-datetime.fromisoformat(waiting).replace(tzinfo=timezone.utc)).total_seconds()//60))
        records.append(dict(client_id=uid,update_id=update,name=name,waiting_since=waiting,last_received=last,waiting_minutes=elapsed,delivered=bool(mid and chat==bot.admin_chat),topic_url=url))
    return {'total':total,'clients':records,'limit':500}


def review_reply(bot,actor,client,update,note):
    """Clear one exact waiting item after human verification; no transport action."""
    if actor not in bot.admins or type(client) is not int or client not in bot.testers:
        raise PermissionError('Unauthorized operator')
    if type(update) is not int or not isinstance(note,str) or not note.strip() or len(note)>240:
        raise ValueError('Specify review note')
    with bot.db:
        owner=bot.db.execute('SELECT owner_id FROM profiles WHERE client_id=?',(client,)).fetchone()
        if not owner or (actor not in bot.supervisors and owner[0]!=actor):
            raise PermissionError('Client not accessible')
        cur=bot.db.execute('DELETE FROM reply_queue WHERE client_id=? AND update_id=?',(client,update))
        if cur.rowcount!=1: raise ValueError('A newer enquiry arrived; refresh')
        bot.db.execute('INSERT INTO reply_reviews(update_id,client_id,actor_id,note) VALUES (?,?,?,?)',(update,client,actor,note.strip()))
    return {'ok':True}


def incidents(bot,actor):
    if actor not in bot.admins or actor not in bot.supervisors:raise PermissionError('Supervisor required')
    rows=bot.db.execute("""SELECT i.update_id,i.created_at,c.client_id,c.direction,p.display_name,
       (SELECT group_concat(o.method,', ') FROM outbox o WHERE o.update_id=i.update_id AND o.state='unknown')
       FROM inbox i LEFT JOIN update_context c ON c.update_id=i.update_id
       LEFT JOIN profiles p ON p.client_id=c.client_id
       LEFT JOIN incident_reviews r ON r.update_id=i.update_id
       WHERE r.update_id IS NULL AND (i.state='unknown' OR EXISTS(
         SELECT 1 FROM outbox o WHERE o.update_id=i.update_id AND o.state='unknown'))
       ORDER BY i.created_at DESC,i.update_id DESC""")
    records=[];total=0
    for update,stamp,uid,direction,name,methods in rows:
        total+=1
        if len(records)>=100:continue
        records.append(dict(id=update,created_at=stamp,client=name if uid in bot.testers else None,direction=direction,methods=methods or ''))
    return {'total':total,'items':records,'limit':100}


def review_incident(bot,actor,update,note):
    if actor not in bot.admins or actor not in bot.supervisors:raise PermissionError('Supervisor required')
    if type(update) is not int or not isinstance(note,str) or not note.strip() or len(note)>240:raise ValueError('Specify review note')
    with bot.db:
        row=bot.db.execute("""SELECT 1 FROM inbox i WHERE i.update_id=? AND (i.state='unknown' OR EXISTS(
            SELECT 1 FROM outbox o WHERE o.update_id=i.update_id AND o.state='unknown'))""",(update,)).fetchone()
        if not row:raise ValueError('No uncertain delivery')
        bot.db.execute('INSERT OR IGNORE INTO incident_reviews(update_id,actor_id,note) VALUES (?,?,?)',(update,actor,note.strip()))
    return {'ok':True}


BUSINESS_TZ=timezone(timedelta(hours=3))


def business_now():
    return datetime.now(BUSINESS_TZ)


def preferences(bot, actor):
    if actor not in bot.admins:raise PermissionError('Unauthorized operator')
    row=bot.db.execute('SELECT signature,reminders FROM operator_preferences WHERE actor_id=?',(actor,)).fetchone()
    return {'signature':row[0] if row else '', 'reminders':bool(row and row[1]),'reminder_service':bool(getattr(bot,'reminders_enabled',False))}


def save_preferences(bot,actor,signature,reminders):
    if actor not in bot.admins:raise PermissionError('Unauthorized operator')
    if not isinstance(signature,str) or len(signature)>120 or any(ord(c)<32 for c in signature) or type(reminders) is not bool:
        raise ValueError('Invalid preferences')
    with bot.db:
        bot.db.execute("""INSERT INTO operator_preferences VALUES (?,?,?)
          ON CONFLICT(actor_id) DO UPDATE SET signature=excluded.signature,reminders=excluded.reminders""",(actor,signature.strip(),int(reminders)))
    return preferences(bot,actor)


def save_followup(bot,actor,deal,version,text,due):
    from audience_policy import initiative_allowed
    if not initiative_allowed(bot):raise PermissionError('Untyped follow-up disabled in audience pilot')
    if not isinstance(text,str) or not text.strip() or len(text)>3000 or not isinstance(due,str) or len(due)!=16:
        raise ValueError('Invalid draft')
    stamp=datetime.fromisoformat(due)
    if stamp.isoformat(timespec='minutes')!=due or stamp.tzinfo is not None:
        raise ValueError('Use Moscow local date and time')
    from sales import active_deal
    with bot.db:
        active_deal(bot.db,deal,version)
        client=bot.db.execute('SELECT client_id FROM deals WHERE id=?',(deal,)).fetchone()[0]
        if contact_blocked(bot.db,client):raise PermissionError('Contact refused')
        current=bot.db.execute('SELECT text,due_at FROM followup_drafts WHERE deal_id=?',(deal,)).fetchone()
        if current==(text.strip(),due):return version
        if bot.db.execute('UPDATE deals SET version=version+1 WHERE id=? AND version=?',(deal,version)).rowcount!=1:
            raise ValueError('Stale deal')
        bot.db.execute("""INSERT INTO followup_drafts(deal_id,text,due_at,actor_id) VALUES (?,?,?,?)
          ON CONFLICT(deal_id) DO UPDATE SET text=excluded.text,due_at=excluded.due_at,actor_id=excluded.actor_id,updated_at=CURRENT_TIMESTAMP""",(deal,text.strip(),due,actor))
        bot.db.execute("INSERT INTO followup_events(deal_id,actor_id,kind,due_at) VALUES (?,?,'saved',?)",(deal,actor,due))
    return version+1


def finish_followup(bot,actor,deal,version,kind):
    if kind not in ('sent_recorded','cancelled'):raise ValueError('Invalid draft action')
    from audience_policy import initiative_allowed
    if kind=='sent_recorded' and not initiative_allowed(bot):raise PermissionError('Untyped follow-up disabled in audience pilot')
    with bot.db:
        row=bot.db.execute('SELECT version,stage FROM deals WHERE id=?',(deal,)).fetchone()
        if not row or row[0]!=version or (kind=='sent_recorded' and row[1] in ('won','lost')):
            raise ValueError('Stale or closed deal')
        if kind=='sent_recorded' and contact_blocked(bot.db,bot.db.execute('SELECT client_id FROM deals WHERE id=?',(deal,)).fetchone()[0]):raise PermissionError('Contact refused')
        draft=bot.db.execute('SELECT due_at FROM followup_drafts WHERE deal_id=?',(deal,)).fetchone()
        if not draft:raise ValueError('Draft unavailable')
        if bot.db.execute('UPDATE deals SET version=version+1 WHERE id=? AND version=?',(deal,version)).rowcount!=1:raise ValueError('Stale deal')
        bot.db.execute('DELETE FROM followup_drafts WHERE deal_id=?',(deal,))
        bot.db.execute('INSERT INTO followup_events(deal_id,actor_id,kind,due_at) VALUES (?,?,?,?)',(deal,actor,kind,draft[0]))
    return version+1


def staff_reminder_tick(bot, now=None):
    """At most one private internal digest per tick and actor/day. No client sends.
    Must run on same single server thread as CRM/Telegram handlers.
    """
    if not getattr(bot,'reminders_enabled',False):return False
    now=now or business_now()
    if now.tzinfo is None:raise ValueError('Aware time required')
    now=now.astimezone(BUSINESS_TZ)
    if not 9<=now.hour<20:return False
    day=now.date().isoformat()
    from crm import registry
    for actor, in bot.db.execute("""SELECT actor_id FROM operator_preferences p WHERE reminders=1
         AND NOT EXISTS(SELECT 1 FROM staff_reminders r WHERE r.actor_id=p.actor_id AND r.business_date=?) ORDER BY actor_id""",(day,)).fetchall():
        if actor not in bot.admins:continue
        data=registry(bot,actor)
        waiting=queue(bot,actor)['total']
        due=data['due_count']; drafts=data['followup_due_count']
        if not (waiting or due or drafts):continue
        with bot.db:
            claim=bot.db.execute("INSERT OR IGNORE INTO staff_reminders(actor_id,business_date,state) VALUES (?,?,'sending')",(actor,day))
        if not claim.rowcount:continue
        try:
            bot.api('sendMessage',chat_id=actor,_timeout=8,text=f'Рабочий день CRM: ждут ответа — {waiting}, задачи к выполнению — {due}, черновики к сроку — {drafts}. Откройте «Продажи».')
        except Exception as exc:
            with bot.db:bot.db.execute("UPDATE staff_reminders SET state='unknown' WHERE actor_id=? AND business_date=?",(actor,day))
            logging.warning('Staff reminder not confirmed (%s)',type(exc).__name__)
        else:
            with bot.db:bot.db.execute("UPDATE staff_reminders SET state='confirmed' WHERE actor_id=? AND business_date=?",(actor,day))
        return True
    return False


def diagnostics(bot,actor):
    if actor not in bot.admins or actor not in bot.supervisors:
        raise PermissionError('Supervisor required')
    db=bot.db
    unknown_topics=unknown_cards=0
    for uid,state,card in db.execute('SELECT client_id,state,card_state FROM client_topics WHERE chat_id=?',(bot.admin_chat,)):
        if uid not in bot.testers:continue
        unknown_topics+=int(state=='unknown')
        unknown_cards+=int(state=='ready' and card=='unknown')
    return {
        'unknown_updates':incidents(bot,actor)['total'],
        'unknown_topics':unknown_topics,'unknown_cards':unknown_cards,
        'waiting':queue(bot,actor)['total'],
        'staff_reminder_unknown':sum(1 for (uid,) in db.execute("SELECT actor_id FROM staff_reminders WHERE state='unknown'") if uid in bot.admins),
        'reminders_enabled':bool(getattr(bot,'reminders_enabled',False)),
        'topic_recoveries':db.execute('SELECT COUNT(*) FROM topic_recovery_events').fetchone()[0],
        'card_recoveries':db.execute('SELECT COUNT(*) FROM card_recovery_events').fetchone()[0],
        'database_readable':True,
    }
