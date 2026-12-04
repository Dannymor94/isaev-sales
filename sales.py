"""Versioned sales workflow for the closed pilot; never schedules sends."""
from datetime import date, datetime, timedelta, timezone
from core import DIRECTIONS

BUSINESS_TZ = timezone(timedelta(hours=3))


def today():
    return datetime.now(BUSINESS_TZ).date().isoformat()


def active_deal(db, deal, version):
    row=db.execute('SELECT stage,version,direction FROM deals WHERE id=?',(deal,)).fetchone()
    if not row or row[1]!=version or row[0] in ('won','lost'):
        raise ValueError('Stale or closed deal')
    return row


def set_next_action(db, deal, version, actor, action, due):
    # Caller checks identity and access, and provides a transaction.
    if not isinstance(action,str) or not isinstance(due,str) or len(action)>240:
        raise ValueError('Invalid next action')
    action=action.strip()
    if bool(action)!=bool(due):
        raise ValueError('Specify both action and date, or clear both')
    if action and (len(due)!=10 or date.fromisoformat(due).isoformat()!=due):
        raise ValueError('Invalid due date')
    active_deal(db,deal,version)
    previous=db.execute('SELECT action,due_date FROM deal_next_actions WHERE deal_id=?',(deal,)).fetchone()
    if previous==(action,due) or (not action and previous is None):
        return version
    cur=db.execute('UPDATE deals SET version=version+1 WHERE id=? AND version=?',(deal,version))
    if cur.rowcount!=1:
        raise ValueError('Stale deal version')
    if action:
        db.execute("""INSERT INTO deal_next_actions(deal_id,action,due_date,actor_id) VALUES (?,?,?,?)
          ON CONFLICT(deal_id) DO UPDATE SET action=excluded.action,due_date=excluded.due_date,
          actor_id=excluded.actor_id,changed_at=CURRENT_TIMESTAMP""",(deal,action,due,actor))
    else:
        db.execute('DELETE FROM deal_next_actions WHERE deal_id=?',(deal,))
    db.execute('INSERT INTO next_action_events(deal_id,action,due_date,actor_id) VALUES (?,?,?,?)',(deal,action,due,actor))
    return version+1


def classify_general(db, deal, version, actor, direction):
    if direction not in DIRECTIONS.values():
        raise ValueError('Unknown direction')
    row=active_deal(db,deal,version)
    if row[2]!='general':
        raise ValueError('Only general enquiries can be classified')
    # Unique active-deal index rejects duplicates; never silently merge.
    cur=db.execute("UPDATE deals SET direction=?,version=version+1 WHERE id=? AND version=? AND direction='general'",
                   (direction,deal,version))
    if cur.rowcount!=1:
        raise ValueError('Stale deal version')
    db.execute("INSERT INTO deal_classification_events(deal_id,old_direction,new_direction,actor_id) VALUES (?,'general',?,?)",
               (deal,direction,actor))
    return version+1


def migrate_corrections(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS deal_corrections(
      id INTEGER PRIMARY KEY,deal_id INTEGER NOT NULL REFERENCES deals(id),
      actor_id INTEGER NOT NULL,old_stage TEXT NOT NULL,reason TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)


def reopen_deal(bot,actor,deal,version,reason):
    """Explicit supervisor correction, never a new payment or client contact."""
    if actor not in bot.admins or actor not in bot.supervisors:raise PermissionError('Supervisor required')
    if type(deal) is not int or type(version) is not int or not isinstance(reason,str) or not reason.strip() or len(reason)>500:
        raise ValueError('Invalid correction')
    db=bot.db
    with db:
        row=db.execute("""SELECT d.client_id,d.direction,d.product_key,d.stage,d.version,p.owner_id
          FROM deals d JOIN profiles p ON p.client_id=d.client_id WHERE d.id=?""",(deal,)).fetchone()
        if not row or row[0] not in bot.testers:raise PermissionError('Deal not accessible')
        client,direction,product,old,actual,owner=row
        if actual!=version or old not in ('won','lost'):raise ValueError('Stale or nonterminal deal')
        if db.execute("SELECT 1 FROM deals WHERE client_id=? AND direction=? AND product_key=? AND stage NOT IN ('won','lost')",(client,direction,product)).fetchone():
            raise ValueError('An active deal already exists')
        cur=db.execute("UPDATE deals SET stage='working',owner_id=?,version=version+1 WHERE id=? AND version=? AND stage=?",(owner,deal,version,old))
        if cur.rowcount!=1:raise ValueError('Stale deal')
        db.execute("INSERT INTO deal_events(deal_id,old_stage,new_stage,actor_id,origin) VALUES (?,?,'working',?,'correction')",(deal,old,actor))
        db.execute('INSERT INTO deal_corrections(deal_id,actor_id,old_stage,reason) VALUES (?,?,?,?)',(deal,actor,old,reason.strip()))
        # Never revive prior followups or next actions after a correction.
        if db.execute('DELETE FROM deal_next_actions WHERE deal_id=?',(deal,)).rowcount:
            db.execute("INSERT INTO next_action_events(deal_id,action,due_date,actor_id) VALUES (?,'','',?)",(deal,actor))
        draft=db.execute('SELECT due_at FROM followup_drafts WHERE deal_id=?',(deal,)).fetchone()
        if draft:
            db.execute('DELETE FROM followup_drafts WHERE deal_id=?',(deal,))
            db.execute("INSERT INTO followup_events(deal_id,actor_id,kind,due_at) VALUES (?,?,'cancelled',?)",(deal,actor,draft[0]))
    return version+1
