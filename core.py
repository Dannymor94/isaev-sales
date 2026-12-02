"""SQLite domain and delivery safety for the single-instance closed pilot."""
import sqlite3

DIRECTIONS = {'Туры и ретриты':'tours','Консультации':'consultations','Книги':'books','Йога и медитация':'yoga'}
DEAL_DIRECTIONS = (*DIRECTIONS.values(), 'general')
STAGES = ('new','working','offered','awaiting_payment','won','lost','deferred')


def migrate(db):
    db.execute('PRAGMA foreign_keys=ON')
    db.execute('PRAGMA busy_timeout=5000')
    db.executescript("""
    BEGIN IMMEDIATE;
    CREATE TABLE IF NOT EXISTS scoped_routes(
      chat_id INTEGER NOT NULL, thread_id INTEGER NOT NULL, message_id INTEGER NOT NULL,
      client_id INTEGER NOT NULL REFERENCES clients(id), PRIMARY KEY(chat_id,thread_id,message_id));
    CREATE TABLE IF NOT EXISTS inbox(
      update_id INTEGER PRIMARY KEY, state TEXT NOT NULL CHECK(state IN ('processing','done','unknown')),
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS outbox(
      update_id INTEGER NOT NULL REFERENCES inbox(update_id), seq INTEGER NOT NULL,
      method TEXT NOT NULL, target INTEGER NOT NULL,
      state TEXT NOT NULL CHECK(state IN ('sending','confirmed','unknown')),
      result_id INTEGER, PRIMARY KEY(update_id,seq));
    CREATE TABLE IF NOT EXISTS deals(
      id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id),
      direction TEXT NOT NULL, product_key TEXT NOT NULL DEFAULT '',
      stage TEXT NOT NULL DEFAULT 'new' CHECK(stage IN ('new','working','offered','awaiting_payment','won','lost','deferred')),
      version INTEGER NOT NULL DEFAULT 0, owner_id INTEGER,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE UNIQUE INDEX IF NOT EXISTS one_open_deal ON deals(client_id,direction,product_key)
      WHERE stage NOT IN ('won','lost');
    CREATE TABLE IF NOT EXISTS deal_events(
      id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL REFERENCES deals(id),
      old_stage TEXT, new_stage TEXT NOT NULL, actor_id INTEGER,
      origin TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS deal_next_actions(
      deal_id INTEGER PRIMARY KEY REFERENCES deals(id),
      action TEXT NOT NULL, due_date TEXT NOT NULL, actor_id INTEGER NOT NULL,
      changed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS next_action_events(
      id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL REFERENCES deals(id),
      action TEXT NOT NULL, due_date TEXT NOT NULL, actor_id INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS deal_classification_events(
      id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL REFERENCES deals(id),
      old_direction TEXT NOT NULL, new_direction TEXT NOT NULL, actor_id INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS catalog_products(
      id INTEGER PRIMARY KEY, direction TEXT NOT NULL, name TEXT NOT NULL,
      price_rub INTEGER NOT NULL CHECK(price_rub>=0), active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
      version INTEGER NOT NULL DEFAULT 0, UNIQUE(direction,name));
    CREATE TABLE IF NOT EXISTS catalog_events(
      id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES catalog_products(id),
      actor_id INTEGER NOT NULL, name TEXT NOT NULL, price_rub INTEGER NOT NULL, active INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS deal_terms(
      deal_id INTEGER PRIMARY KEY REFERENCES deals(id), product_name TEXT NOT NULL,
      price_rub INTEGER NOT NULL CHECK(price_rub>=0));
    CREATE TABLE IF NOT EXISTS deal_term_events(
      id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL REFERENCES deals(id), actor_id INTEGER NOT NULL,
      product_key TEXT NOT NULL, product_name TEXT NOT NULL, price_rub INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS payment_entries(
      id INTEGER PRIMARY KEY, deal_id INTEGER NOT NULL REFERENCES deals(id), actor_id INTEGER NOT NULL,
      amount_rub INTEGER NOT NULL CHECK(amount_rub!=0), note TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS core_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    COMMIT;
    """)
    # Old route rows lack a verified group/thread: intentionally never import.
    with db:
        if not db.execute("SELECT 1 FROM core_meta WHERE key='legacy_interests_v1'").fetchone():
            for client, interest in db.execute('SELECT id,interest FROM clients').fetchall():
                if interest in DIRECTIONS:
                    open_deal(db, client, DIRECTIONS[interest], origin='legacy')
            db.execute("INSERT INTO core_meta VALUES ('legacy_interests_v1','done')")


def open_deal(db, client, direction, product='', origin='telegram'):
    if direction not in DEAL_DIRECTIONS:
        raise ValueError('Unknown direction')
    cur = db.execute("""INSERT OR IGNORE INTO deals(client_id,direction,product_key) VALUES (?,?,?)""",
                     (client,direction,product))
    if cur.rowcount:
        deal = cur.lastrowid
        db.execute("INSERT INTO deal_events(deal_id,new_stage,origin) VALUES (?,'new',?)",(deal,origin))
        return deal
    return db.execute("""SELECT id FROM deals WHERE client_id=? AND direction=? AND product_key=?
                         AND stage NOT IN ('won','lost')""",(client,direction,product)).fetchone()[0]


def change_stage(db, deal, expected_version, stage, actor, admins, *, unrestricted=False):
    """Server-side service; actor and roles must come from authenticated context."""
    if actor not in admins or stage not in STAGES:
        raise PermissionError('Unauthorized or invalid stage')
    row = db.execute('SELECT stage,version,owner_id FROM deals WHERE id=?',(deal,)).fetchone()
    if not row or (not unrestricted and row[2] != actor):
        raise PermissionError('Deal not accessible')
    if row[1] != expected_version:
        raise ValueError('Stale deal version')
    if row[0] == stage:
        return expected_version
    if row[0] in ('won','lost'):
        raise ValueError('Closed deal cannot be reopened; create a new deal')
    result = db.execute('UPDATE deals SET stage=?,version=version+1 WHERE id=? AND version=?',
                        (stage,deal,expected_version))
    if result.rowcount != 1:
        raise ValueError('Stale deal version')
    db.execute("INSERT INTO deal_events(deal_id,old_stage,new_stage,actor_id,origin) VALUES (?,?,?,?,'operator')",
               (deal,row[0],stage,actor))
    return expected_version + 1


def remember_route(db, chat, thread, message, client):
    db.execute('INSERT OR IGNORE INTO scoped_routes VALUES (?,?,?,?)',(chat,thread,message,client))
    if lookup_route(db,chat,thread,message) != client:
        raise RuntimeError('Conflicting message route')


def lookup_route(db, chat, thread, message):
    row = db.execute('SELECT client_id FROM scoped_routes WHERE chat_id=? AND thread_id=? AND message_id=?',
                     (chat,thread,message)).fetchone()
    return row[0] if row else None


class Delivery:
    """Inline outbox dispatch. Never blindly replay a possibly sent operation."""
    def __init__(self, db, api, update):
        self.db,self.api,self.update,self.seq=db,api,update,0

    def send(self, method, **kwargs):
        self.seq += 1
        key = (self.update,self.seq)
        # Commit intent and all earlier domain changes before the external call.
        self.db.execute("INSERT INTO outbox(update_id,seq,method,target,state) VALUES (?,?,?,?,'sending')",
                        (*key,method,kwargs['chat_id']))
        self.db.commit()
        try:
            result = self.api(method, **kwargs)
            self.db.execute("UPDATE outbox SET state='confirmed',result_id=? WHERE update_id=? AND seq=?",
                            (result.get('message_id',result.get('message_thread_id')),*key))
            self.db.commit()
            return result
        except Exception:
            self.db.rollback()
            self.db.execute("UPDATE outbox SET state='unknown' WHERE update_id=? AND seq=? AND state='sending'",key)
            self.db.commit()
            raise


def recover_interrupted(db):
    """Run only at startup of the sole instance. No network retries."""
    with db:
        db.execute("UPDATE outbox SET state='unknown' WHERE state='sending'")
        db.execute("UPDATE inbox SET state='unknown' WHERE state='processing'")
