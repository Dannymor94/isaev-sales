"""Manual sales workspace: pending replies and supervisor reconciliation.
No automatic messages or retries. Existing business tables remain authoritative.
"""
from datetime import datetime, timezone


def migrate_stable(db):
    db.executescript("""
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
    return bool(bot.db.execute("""SELECT 1 FROM update_context c JOIN outbox o ON o.update_id=c.update_id
      LEFT JOIN incident_reviews r ON r.update_id=c.update_id
      WHERE c.client_id=? AND c.direction='out' AND o.target=? AND o.method IN ('sendMessage','copyMessage')
      AND o.state IN ('sending','unknown') AND r.update_id IS NULL LIMIT 1""",(client,client)).fetchone())


def queue(bot, actor):
    if actor not in bot.admins: raise PermissionError('Unauthorized operator')
    supervisor=actor in bot.supervisors
    records=[]
    total=0
    for uid,name,owner,chat,thread,mid,waiting,last,update in bot.db.execute("""SELECT q.client_id,p.display_name,p.owner_id,q.chat_id,q.thread_id,q.message_id,q.waiting_since,q.last_received,q.update_id
       FROM reply_queue q JOIN profiles p ON p.client_id=q.client_id ORDER BY q.waiting_since,q.client_id"""):
        if uid not in bot.testers or (not supervisor and owner!=actor):continue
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
