"""AUD-02 offline increment: source attribution for existing pilot prospects.
No Bot/CRM wiring, new contacts, consent changes, provider access or sends.
"""
import csv
import io
import json
import re
from contextlib import contextmanager
from hashlib import sha256
from prospects import supervisor, target_ok, effective_permission, text

MAX_ROWS = 100
MAX_BYTES = 32768
KEY = re.compile(r'[a-z0-9][a-z0-9_-]{0,47}')
BATCH = re.compile(r'[A-Za-z0-9_-]{16,80}')

def digest(value):
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                            separators=(',', ':')).encode()).hexdigest()

@contextmanager
def transaction(db):
    if db.in_transaction:
        raise RuntimeError('Audience requires own transaction')
    if db.execute('PRAGMA foreign_keys').fetchone() != (1,):
        raise RuntimeError('Audience requires foreign key enforcement')
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise

def migrate_audience(db):
    """Explicit offline migration; never call inside another transaction."""
    with transaction(db):
        for sql in (
            """CREATE TABLE IF NOT EXISTS audience_sources(
                source_id TEXT PRIMARY KEY NOT NULL, label TEXT NOT NULL,
                actor_id INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS audience_batches(
                batch_id TEXT PRIMARY KEY NOT NULL, actor_id INTEGER NOT NULL,
                payload_digest TEXT NOT NULL, added INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
            """CREATE TABLE IF NOT EXISTS audience_attribution(
                target_id INTEGER NOT NULL REFERENCES prospects(target_id),
                source_id TEXT NOT NULL REFERENCES audience_sources(source_id),
                batch_id TEXT NOT NULL REFERENCES audience_batches(batch_id),
                actor_id INTEGER NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(target_id,source_id))""",
        ):
            db.execute(sql)
        for table in ('audience_sources','audience_batches','audience_attribution'):
            for action in ('UPDATE','DELETE'):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()}
                    BEFORE {action} ON {table}
                    BEGIN SELECT RAISE(ABORT,'Immutable audience provenance'); END""")

        # SQLite REPLACE can bypass delete triggers when recursive_triggers is off.
        for table, predicate in (
            ('audience_sources','source_id=NEW.source_id'),
            ('audience_batches','batch_id=NEW.batch_id'),
            ('audience_attribution','target_id=NEW.target_id AND source_id=NEW.source_id'),
        ):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_replace
                BEFORE INSERT ON {table} WHEN EXISTS (SELECT 1 FROM {table} WHERE {predicate})
                BEGIN SELECT RAISE(ABORT,'Immutable audience provenance'); END""")

def guard(bot, actor):
    supervisor(bot, actor)
    if getattr(bot, 'audience_offline_enabled', False) is not True:
        raise PermissionError('Offline audience feature disabled')

def source_key(value):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise ValueError('Invalid source')
    return value

def register_source(bot, actor, source_id, label):
    guard(bot, actor)
    source_id = source_key(source_id)
    label = text(label, 100)
    with transaction(bot.db):
        row = bot.db.execute('SELECT label FROM audience_sources WHERE source_id=?',
                             (source_id,)).fetchone()
        if row:
            if row[0] != label:
                raise ValueError('Conflicting source')
        else:
            bot.db.execute('INSERT INTO audience_sources(source_id,label,actor_id) VALUES (?,?,?)',
                           (source_id,label,actor))
    return {'source_id':source_id}

def parse_csv(raw):
    if not isinstance(raw, str) or len(raw)>MAX_BYTES or len(raw.encode('utf-8'))>MAX_BYTES:
        raise ValueError('Invalid CSV size')
    try:
        reader = csv.reader(io.StringIO(raw, newline=''), strict=True)
        if next(reader, None) != ['target_id','source_id']:
            raise ValueError('Expected target_id,source_id')
        rows = set()
        count = 0
        for row in reader:
            count += 1
            if count > MAX_ROWS or len(row)!=2 or not re.fullmatch(r'[1-9][0-9]{0,15}',row[0]):
                raise ValueError('Invalid CSV row')
            target = int(row[0])
            if target > 2**53-1:
                raise ValueError('Invalid target')
            pair = (target, source_key(row[1]))
            if pair in rows:
                raise ValueError('Duplicate CSV row')
            rows.add(pair)
        if not rows:
            raise ValueError('Empty batch')
        return sorted(rows)
    except csv.Error as exc:
        raise ValueError('Invalid CSV') from exc

def snapshot(bot, actor, rows):
    result = []
    for target, source in rows:
        target_ok(bot, target)
        p = bot.db.execute('SELECT version FROM prospects WHERE target_id=?',(target,)).fetchone()
        if p is None:
            raise ValueError('Unknown prospect; reconcile explicitly')
        if not bot.db.execute('SELECT 1 FROM audience_sources WHERE source_id=?',(source,)).fetchone():
            raise ValueError('Unknown source')
        # Never treat attribution as permission; refused contacts are not imported.
        permission = effective_permission(bot.db,target)
        if permission == 'declined' or bot.db.execute('SELECT 1 FROM contact_restriction_events WHERE client_id=? AND blocked=1',(target,)).fetchone():
            raise PermissionError('Contact refused')
        linked = bool(bot.db.execute('SELECT 1 FROM audience_attribution WHERE target_id=? AND source_id=?',
                                     (target,source)).fetchone())
        result.append((target,source,p[0],permission,linked))
    return {'fingerprint':digest([actor,result]),'rows':len(result),
            'new':sum(not r[-1] for r in result),'existing':sum(r[-1] for r in result)}

def preview(bot, actor, raw):
    guard(bot, actor)
    rows = parse_csv(raw)
    with transaction(bot.db):
        return snapshot(bot,actor,rows)

def apply(bot, actor, raw, batch_id, fingerprint):
    guard(bot, actor)
    if not isinstance(batch_id,str) or not BATCH.fullmatch(batch_id):
        raise ValueError('Invalid batch')
    if not isinstance(fingerprint,str) or not re.fullmatch(r'[0-9a-f]{64}',fingerprint):
        raise ValueError('Invalid fingerprint')
    rows = parse_csv(raw)
    payload = digest([rows,fingerprint])
    with transaction(bot.db):
        # Recheck current scope and refusal even on replay.
        current = snapshot(bot,actor,rows)
        old = bot.db.execute('SELECT actor_id,payload_digest,added FROM audience_batches WHERE batch_id=?',
                             (batch_id,)).fetchone()
        if old:
            if old[:2] != (actor,payload):
                raise ValueError('Conflicting batch reuse')
            return {'added':old[2],'replayed':True}
        if current['fingerprint']!=fingerprint:
            raise ValueError('Stale preview')
        bot.db.execute('INSERT INTO audience_batches(batch_id,actor_id,payload_digest,added) VALUES (?,?,?,?)',
                       (batch_id,actor,payload,current['new']))
        for target,source in rows:
            if not bot.db.execute('SELECT 1 FROM audience_attribution WHERE target_id=? AND source_id=?',
                                  (target,source)).fetchone():
                bot.db.execute("""INSERT INTO audience_attribution(target_id,source_id,batch_id,actor_id)
                    VALUES (?,?,?,?)""", (target,source,batch_id,actor))
    return {'added':current['new'],'replayed':False}
