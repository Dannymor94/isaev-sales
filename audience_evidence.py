"""Offline synthetic evidence model. No real-data or send authorization."""
from audience import guard, transaction, source_key
from audience_onboarding import EVIDENCE, check_scope
from prospects import target_ok, effective_permission, text

PURPOSE='tour_marketing'

def migrate_evidence(db):
    with transaction(db):
        for sql in (
            """CREATE TABLE IF NOT EXISTS audience_tours(
                tour_id TEXT PRIMARY KEY NOT NULL,label TEXT NOT NULL,actor_id INTEGER NOT NULL)""",
            """CREATE TABLE IF NOT EXISTS audience_participation(
                target_id INTEGER NOT NULL REFERENCES prospects(target_id),
                tour_id TEXT NOT NULL REFERENCES audience_tours(tour_id),
                evidence_ref TEXT NOT NULL,actor_id INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(target_id,tour_id))""",
            """CREATE TABLE IF NOT EXISTS audience_participation_retractions(
                target_id INTEGER NOT NULL,tour_id TEXT NOT NULL,evidence_ref TEXT NOT NULL,
                actor_id INTEGER NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(target_id,tour_id),
                FOREIGN KEY(target_id,tour_id) REFERENCES audience_participation(target_id,tour_id))""",
            """CREATE TABLE IF NOT EXISTS audience_consent_events(
                target_id INTEGER NOT NULL REFERENCES prospects(target_id),
                purpose TEXT NOT NULL CHECK(purpose='tour_marketing'),
                version INTEGER NOT NULL CHECK(version>0),
                decision TEXT NOT NULL CHECK(decision IN ('granted','revoked')),
                evidence_ref TEXT NOT NULL,actor_id INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(target_id,purpose,version))""",
        ):
            db.execute(sql)
        for table,predicate in (
            ('audience_tours','tour_id=NEW.tour_id'),
            ('audience_participation','target_id=NEW.target_id AND tour_id=NEW.tour_id'),
            ('audience_participation_retractions','target_id=NEW.target_id AND tour_id=NEW.tour_id'),
            ('audience_consent_events','target_id=NEW.target_id AND purpose=NEW.purpose AND version=NEW.version'),
        ):
            for action in ('UPDATE','DELETE'):
                db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_{action.lower()}
                    BEFORE {action} ON {table}
                    BEGIN SELECT RAISE(ABORT,'Immutable pilot evidence'); END""")
            db.execute(f"""CREATE TRIGGER IF NOT EXISTS {table}_no_replace BEFORE INSERT ON {table}
                WHEN EXISTS (SELECT 1 FROM {table} WHERE {predicate})
                BEGIN SELECT RAISE(ABORT,'Immutable pilot evidence'); END""")

def evidence_ref(value):
    if not isinstance(value,str) or not EVIDENCE.fullmatch(value):
        raise ValueError('Invalid opaque evidence reference')
    return value

def prospect(bot,target):
    target_ok(bot,target)
    if not bot.db.execute('SELECT 1 FROM prospects WHERE target_id=?',(target,)).fetchone():
        raise ValueError('Unknown prospect')

def register_tour(bot,actor,tour_id,label):
    guard(bot,actor)
    tour_id=source_key(tour_id);label=text(label,100)
    with transaction(bot.db):
        row=bot.db.execute('SELECT label FROM audience_tours WHERE tour_id=?',(tour_id,)).fetchone()
        if row:
            if row[0]!=label:raise ValueError('Conflicting tour')
        else:
            bot.db.execute('INSERT INTO audience_tours VALUES (?,?,?)',(tour_id,label,actor))
    return {'tour_id':tour_id}

def confirm_participation(bot,actor,target,tour_id,evidence,verified):
    guard(bot,actor)
    if verified is not True:raise PermissionError('Explicit evidence review required')
    tour_id=source_key(tour_id);evidence=evidence_ref(evidence)
    with transaction(bot.db):
        prospect(bot,target)
        check_scope(bot,target)
        if not bot.db.execute('SELECT 1 FROM audience_tours WHERE tour_id=?',(tour_id,)).fetchone():
            raise ValueError('Unknown tour')
        row=bot.db.execute('SELECT evidence_ref FROM audience_participation WHERE target_id=? AND tour_id=?',(target,tour_id)).fetchone()
        if row:
            if bot.db.execute('SELECT 1 FROM audience_participation_retractions WHERE target_id=? AND tour_id=?',(target,tour_id)).fetchone():raise ValueError('Retracted participation requires reconciliation')
            if row[0]!=evidence:raise ValueError('Conflicting evidence; reconcile')
            return {'replayed':True}
        bot.db.execute('INSERT INTO audience_participation(target_id,tour_id,evidence_ref,actor_id) VALUES (?,?,?,?)',
                       (target,tour_id,evidence,actor))
    return {'replayed':False}

def retract_participation(bot,actor,target,tour_id,evidence,verified):
    guard(bot,actor)
    if verified is not True:raise PermissionError('Explicit evidence review required')
    tour_id=source_key(tour_id);evidence=evidence_ref(evidence)
    with transaction(bot.db):
        prospect(bot,target)
        if not bot.db.execute('SELECT 1 FROM audience_participation WHERE target_id=? AND tour_id=?',(target,tour_id)).fetchone():
            raise ValueError('Unknown participation')
        row=bot.db.execute('SELECT evidence_ref FROM audience_participation_retractions WHERE target_id=? AND tour_id=?',(target,tour_id)).fetchone()
        if row:
            if row[0]!=evidence:raise ValueError('Conflicting retraction')
            return {'replayed':True}
        bot.db.execute('INSERT INTO audience_participation_retractions(target_id,tour_id,evidence_ref,actor_id) VALUES (?,?,?,?)',(target,tour_id,evidence,actor))
    return {'replayed':False}

def latest(db,target):
    return db.execute('SELECT version,decision FROM audience_consent_events WHERE target_id=? AND purpose=? ORDER BY version DESC LIMIT 1',
                      (target,PURPOSE)).fetchone() or (0,'unknown')

def record_consent(bot,actor,target,purpose,decision,version,evidence,verified):
    guard(bot,actor)
    if purpose!=PURPOSE or decision not in ('granted','revoked') or type(version) is not int or version<0:
        raise ValueError('Invalid consent operation')
    if verified is not True:raise PermissionError('Explicit evidence review required')
    evidence=evidence_ref(evidence)
    with transaction(bot.db):
        prospect(bot,target)
        current=latest(bot.db,target)
        if current[0]!=version:raise ValueError('Stale consent version')
        if decision=='granted':
            check_scope(bot,target)
            if current[1]=='revoked':raise PermissionError('Revocation terminal in pilot')
            if current[1]=='granted':raise ValueError('Already granted')
        elif current[1]=='revoked':
            raise ValueError('Already revoked')
        bot.db.execute('INSERT INTO audience_consent_events(target_id,purpose,version,decision,evidence_ref,actor_id) VALUES (?,?,?,?,?,?)',
                       (target,PURPOSE,version+1,decision,evidence,actor))
    return {'version':version+1,'decision':decision}

def marketing_status(bot,actor,target):
    """Read-only eligibility assessment, NEVER a permission to send."""
    guard(bot,actor)
    with transaction(bot.db):
        prospect(bot,target)
        version,decision=latest(bot.db,target)
        blocked=False
        try:check_scope(bot,target)
        except PermissionError:blocked=True
        legacy=effective_permission(bot.db,target)
        # Both independent gates must be affirmative. No implicit consent from participation.
        eligible=not blocked and legacy=='granted' and decision=='granted'
        return {'version':version,'decision':decision,'legacy_permission':legacy,
                'eligible_for_review':eligible,'send_authorized':False}
