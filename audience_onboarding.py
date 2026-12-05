"""AUD-02B offline registration of new allowlisted synthetic prospects.

No runtime API, provider calls, consent grant, participation inference or real data.
"""
import csv
import io
import re
from audience import (MAX_BYTES, MAX_ROWS, BATCH, digest, guard, source_key,
                      transaction)
from core import DEAL_DIRECTIONS
from prospects import create_in_transaction, target_ok, effective_permission, text

HEADER = ['target_id','name','source_id','direction','evidence_ref']
EVIDENCE = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,79}')

def migrate_onboarding(db):
    with transaction(db):
        db.execute("""CREATE TABLE IF NOT EXISTS audience_onboarding_evidence(
            target_id INTEGER PRIMARY KEY NOT NULL REFERENCES prospects(target_id),
            source_id TEXT NOT NULL REFERENCES audience_sources(source_id),
            batch_id TEXT NOT NULL REFERENCES audience_batches(batch_id),
            evidence_ref TEXT NOT NULL, actor_id INTEGER NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(target_id,source_id) REFERENCES audience_attribution(target_id,source_id))""")
        for action in ('UPDATE','DELETE'):
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS audience_onboarding_no_{action.lower()}
                BEFORE {action} ON audience_onboarding_evidence
                BEGIN SELECT RAISE(ABORT,'Immutable onboarding evidence'); END""")
        db.execute("""CREATE TRIGGER IF NOT EXISTS audience_onboarding_no_replace
            BEFORE INSERT ON audience_onboarding_evidence
            WHEN EXISTS (SELECT 1 FROM audience_onboarding_evidence WHERE target_id=NEW.target_id)
            BEGIN SELECT RAISE(ABORT,'Immutable onboarding evidence'); END""")

def parse(raw):
    if not isinstance(raw,str) or len(raw)>MAX_BYTES:
        raise ValueError('Invalid CSV size')
    try:
        if len(raw.encode('utf-8'))>MAX_BYTES:raise ValueError('Invalid CSV size')
        reader=csv.reader(io.StringIO(raw,newline=''),strict=True)
        if next(reader,None)!=HEADER:raise ValueError('Invalid onboarding header')
        rows={}
        for row in reader:
            if len(rows)>=MAX_ROWS or len(row)!=5 or not re.fullmatch(r'[1-9][0-9]{0,15}',row[0]):
                raise ValueError('Invalid onboarding row')
            target=int(row[0])
            if target>2**53-1 or target in rows:raise ValueError('Invalid or duplicate identity')
            name=text(row[1],120)
            if any(ord(c)<32 or ord(c)==127 for c in name):raise ValueError('Invalid name')
            source=source_key(row[2]);direction=row[3];evidence=row[4]
            if direction not in DEAL_DIRECTIONS or not EVIDENCE.fullmatch(evidence):
                raise ValueError('Invalid direction or evidence reference')
            rows[target]=(target,name,source,direction,evidence)
        if not rows:raise ValueError('Empty batch')
        return [rows[k] for k in sorted(rows)]
    except (csv.Error,UnicodeError) as exc:
        raise ValueError('Invalid CSV') from exc

def check_scope(bot,target):
    target_ok(bot,target)
    if effective_permission(bot.db,target)=='declined':
        raise PermissionError('Contact refused')
    if bot.db.execute('SELECT 1 FROM contact_restriction_events WHERE client_id=? AND blocked=1',(target,)).fetchone():
        raise PermissionError('Historical refusal requires reconciliation')

def inspect_new(bot,actor,rows):
    state=[]
    for target,name,source,direction,evidence in rows:
        check_scope(bot,target)
        # Existing identities must use existing attribution or manual reconciliation.
        for table,column in (('prospects','target_id'),('clients','id'),('profiles','client_id'),('invitations','target_id')):
            if bot.db.execute(f'SELECT 1 FROM {table} WHERE {column}=?',(target,)).fetchone():
                raise ValueError('Existing identity; reconcile explicitly')
        registered=bot.db.execute('SELECT label FROM audience_sources WHERE source_id=?',(source,)).fetchone()
        if registered is None:raise ValueError('Unknown source')
        state.append((target,name,source,registered[0],direction,evidence))
    return {'rows':len(rows),'fingerprint':digest(['onboard-v1',actor,state])}

def preview(bot,actor,raw):
    guard(bot,actor)
    rows=parse(raw)
    with transaction(bot.db):
        return inspect_new(bot,actor,rows)

def apply(bot,actor,raw,batch_id,fingerprint):
    guard(bot,actor)
    if not isinstance(batch_id,str) or not BATCH.fullmatch(batch_id):
        raise ValueError('Invalid batch')
    if not isinstance(fingerprint,str) or not re.fullmatch(r'[0-9a-f]{64}',fingerprint):
        raise ValueError('Invalid fingerprint')
    rows=parse(raw)
    payload=digest(['onboard-v1',rows,fingerprint])
    with transaction(bot.db):
        old=bot.db.execute('SELECT actor_id,payload_digest,added FROM audience_batches WHERE batch_id=?',(batch_id,)).fetchone()
        if old:
            if old[:2]!=(actor,payload):raise ValueError('Conflicting batch reuse')
            for target,*_ in rows:
                check_scope(bot,target)
                if not bot.db.execute('SELECT 1 FROM audience_onboarding_evidence WHERE target_id=? AND batch_id=?',(target,batch_id)).fetchone():
                    raise ValueError('Onboarding receipt mismatch')
            return {'added':old[2],'replayed':True}
        if inspect_new(bot,actor,rows)['fingerprint']!=fingerprint:
            raise ValueError('Stale preview')
        bot.db.execute('INSERT INTO audience_batches(batch_id,actor_id,payload_digest,added) VALUES (?,?,?,?)',
                       (batch_id,actor,payload,len(rows)))
        for target,name,source,direction,evidence in rows:
            # Use canonical legacy prospect workflow; no nested commit.
            label=bot.db.execute('SELECT label FROM audience_sources WHERE source_id=?',(source,)).fetchone()[0]
            create_in_transaction(bot,actor,dict(target_id=target,name=name,source=label,direction=direction))
            if effective_permission(bot.db,target)!='unknown':
                raise PermissionError('New prospect must have unknown permission')
            bot.db.execute('INSERT INTO audience_attribution(target_id,source_id,batch_id,actor_id) VALUES (?,?,?,?)',
                           (target,source,batch_id,actor))
            bot.db.execute("""INSERT INTO audience_onboarding_evidence(target_id,source_id,batch_id,evidence_ref,actor_id)
                VALUES (?,?,?,?,?)""",(target,source,batch_id,evidence,actor))
    return {'added':len(rows),'replayed':False}
