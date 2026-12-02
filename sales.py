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
