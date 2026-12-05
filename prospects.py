"""Manual pre-bot contacts. Pilot identities only; no external send capability."""
from core import DEAL_DIRECTIONS
from stable import contact_blocked, set_contact

PAGE=40
RESULTS=('contacted','no_reply','interested','question','declined','note')
PERMISSIONS=('unknown','granted','declined')


def migrate_prospects(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS prospects(
      target_id INTEGER PRIMARY KEY, name TEXT NOT NULL, source TEXT NOT NULL,
      direction TEXT NOT NULL, permission TEXT NOT NULL DEFAULT 'unknown'
      CHECK(permission IN ('unknown','granted','declined')),
      version INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS prospect_events(
      id INTEGER PRIMARY KEY, target_id INTEGER NOT NULL REFERENCES prospects(target_id),
      actor_id INTEGER NOT NULL, kind TEXT NOT NULL, note TEXT NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS prospect_event_target ON prospect_events(target_id,id);
    """)


def supervisor(bot,actor):
    if actor not in bot.admins or actor not in bot.supervisors:
        raise PermissionError('Supervisor required')


def target_ok(bot,target):
    if type(target) is not int or target not in bot.testers:
        raise PermissionError('Only pilot identities')


def text(value,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise ValueError('Invalid text')
    return value.strip()


def effective_permission(db,target):
    row=db.execute('SELECT permission FROM prospects WHERE target_id=?',(target,)).fetchone()
    if contact_blocked(db,target):return 'declined'
    return row[0] if row else None


def invite_allowed(db,target):
    return effective_permission(db,target) in (None,'granted')


def add_event(db,target,actor,kind,note):
    db.execute('INSERT INTO prospect_events(target_id,actor_id,kind,note) VALUES (?,?,?,?)',(target,actor,kind,note))


def create_in_transaction(bot,actor,data):
    if not bot.db.in_transaction:raise RuntimeError('Prospect creation requires transaction')
    supervisor(bot,actor)
    target=data.get('target_id');target_ok(bot,target)
    name=text(data.get('name'),120);source=text(data.get('source'),100)
    direction=data.get('direction')
    if direction not in DEAL_DIRECTIONS:raise ValueError('Invalid direction')
    existing=bot.db.execute('SELECT name,source,direction FROM prospects WHERE target_id=?',(target,)).fetchone()
    if existing:
        if existing!=(name,source,direction):raise ValueError('Contact already exists')
        return {'target_id':target}
    if bot.db.execute('SELECT 1 FROM invitations WHERE target_id=? AND state IN (\'prepared\',\'sent\')',(target,)).fetchone():
        raise ValueError('Existing invitation: use existing workflow before creating prospect')
    permission='declined' if contact_blocked(bot.db,target) or bot.db.execute("SELECT 1 FROM invitations WHERE target_id=? AND state='declined'",(target,)).fetchone() else 'unknown'
    bot.db.execute('INSERT INTO prospects(target_id,name,source,direction,permission) VALUES (?,?,?,?,?)',(target,name,source,direction,permission))
    add_event(bot.db,target,actor,'created','Контакт зарегистрирован вручную')
    return {'target_id':target}



def create(bot,actor,data):
    with bot.db:
        # SQLite's context manager does not begin a transaction until a write.
        if not bot.db.in_transaction:bot.db.execute('BEGIN IMMEDIATE')
        return create_in_transaction(bot,actor,data)


def update(bot,actor,data):
    supervisor(bot,actor)
    target=data.get('target_id');target_ok(bot,target)
    version=data.get('version')
    if type(version) is not int:raise ValueError('Invalid version')
    kind=data.get('kind');note=text(data.get('note'),500)
    if kind not in (*RESULTS,'permission_granted'):raise ValueError('Invalid event')
    with bot.db:
        row=bot.db.execute('SELECT permission,version FROM prospects WHERE target_id=?',(target,)).fetchone()
        if not row or row[1]!=version:raise ValueError('Stale prospect')
        effective=effective_permission(bot.db,target)
        if effective=='declined' and kind not in ('note','declined'):raise PermissionError('Contact refused')
        if kind in ('contacted','no_reply','interested','question') and effective!='granted':
            raise PermissionError('Record explicit permission first')
        permission='granted' if kind=='permission_granted' else 'declined' if kind=='declined' else row[0]
        if bot.db.execute('UPDATE prospects SET permission=?,version=version+1 WHERE target_id=? AND version=?',(permission,target,version)).rowcount!=1:
            raise ValueError('Stale prospect')
        add_event(bot.db,target,actor,kind,note)
        if kind=='declined':set_contact(bot.db,target,actor,True,'prospect_refusal')
    return {'version':version+1}


def invite(bot,actor,data):
    supervisor(bot,actor)
    target=data.get('target_id');target_ok(bot,target)
    version=data.get('version')
    if type(version) is not int:raise ValueError('Invalid version')
    from first_touch import prepare
    with bot.db:
        row=bot.db.execute('SELECT source,direction,version FROM prospects WHERE target_id=?',(target,)).fetchone()
        if not row or row[2]!=version:raise ValueError('Stale prospect')
        if effective_permission(bot.db,target)!='granted':raise PermissionError('Permission required')
        iid=prepare(bot,actor,target,row[0],row[1],True)
    return {'id':iid}


def registry(bot,actor,search='',offset=0):
    supervisor(bot,actor)
    if not isinstance(search,str) or len(search)>120 or type(offset) is not int or offset<0:raise ValueError('Invalid search')
    query=search.strip().casefold()
    rows=[];total=0
    for target,name,source,direction,permission,version,created,state in bot.db.execute("""
      SELECT p.target_id,p.name,p.source,p.direction,p.permission,p.version,p.created_at,i.state
      FROM prospects p LEFT JOIN invitations i ON i.target_id=p.target_id ORDER BY p.created_at DESC,p.target_id DESC
      """):
        if target not in bot.testers or (query and query not in f'{target} {name} {source}'.casefold()):continue
        total+=1
        if total<=offset or len(rows)>=PAGE:continue
        history=[dict(kind=k,note=n,actor_id=a,created_at=d) for k,n,a,d in bot.db.execute(
            'SELECT kind,note,actor_id,created_at FROM prospect_events WHERE target_id=? ORDER BY id DESC LIMIT 10',(target,))]
        profile=bool(bot.db.execute('SELECT 1 FROM profiles WHERE client_id=?',(target,)).fetchone())
        rows.append(dict(target_id=target,name=name,source=source,direction=direction,permission=effective_permission(bot.db,target),
          version=version,created_at=created,invitation_state=state,profile_exists=profile,history=history))
    return {'items':rows,'total':total,'offset':offset,'limit':PAGE}
