"""V0.8 persistence candidate. Offline integration only; no transport or LLM.
Call on the sole SQLite connection, outside any surrounding transaction.
"""
from contextlib import contextmanager
from dataclasses import asdict
from hashlib import sha256
import json
import re
from scenario_spike import compile_graph, propose, Context
from prospects import effective_permission
from stable import contact_blocked, outbound_unresolved, set_contact
from crm import visible_deal

def canonical(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=True,separators=(',',':'))

def digest(value):
    return sha256(canonical(value).encode()).hexdigest()

@contextmanager
def transaction(db):
    if db.in_transaction:raise RuntimeError('Scenario requires own transaction')
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise

def migrate_scenarios(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS scenario_graphs(
      graph_id TEXT NOT NULL,version INTEGER NOT NULL,digest TEXT NOT NULL UNIQUE,
      spec TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN ('draft','published')),
      revision INTEGER NOT NULL DEFAULT 0,actor_id INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      PRIMARY KEY(graph_id,version));
    CREATE TABLE IF NOT EXISTS scenario_instances(
      deal_id INTEGER PRIMARY KEY REFERENCES deals(id),client_id INTEGER NOT NULL REFERENCES clients(id),
      graph_digest TEXT NOT NULL REFERENCES scenario_graphs(digest),
      state TEXT NOT NULL,version INTEGER NOT NULL DEFAULT 0,
      refusal_epoch INTEGER NOT NULL,created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS scenario_transitions(
      id INTEGER PRIMARY KEY,deal_id INTEGER NOT NULL REFERENCES scenario_instances(deal_id),
      actor_id INTEGER NOT NULL,request_id TEXT NOT NULL,
      fingerprint TEXT NOT NULL,graph_digest TEXT NOT NULL,
      source_state TEXT NOT NULL,event TEXT NOT NULL,target_state TEXT NOT NULL,
      action TEXT NOT NULL CHECK(action IN ('draft','review','stop')),
      template_key TEXT,reason TEXT NOT NULL,source_update INTEGER,
      from_version INTEGER NOT NULL,to_version INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
      UNIQUE(deal_id,request_id),UNIQUE(deal_id,to_version));
    CREATE UNIQUE INDEX IF NOT EXISTS scenario_source_once
      ON scenario_transitions(deal_id,source_update) WHERE source_update IS NOT NULL AND action!='review';
    CREATE INDEX IF NOT EXISTS scenario_transition_deal ON scenario_transitions(deal_id,id);
    CREATE TRIGGER IF NOT EXISTS scenario_published_immutable_update
      BEFORE UPDATE ON scenario_graphs WHEN OLD.status='published'
      BEGIN SELECT RAISE(ABORT,'Published graph is immutable'); END;
    CREATE TRIGGER IF NOT EXISTS scenario_published_immutable_delete
      BEFORE DELETE ON scenario_graphs WHEN OLD.status='published'
      BEGIN SELECT RAISE(ABORT,'Published graph is immutable'); END;
    CREATE TRIGGER IF NOT EXISTS scenario_journal_immutable_update
      BEFORE UPDATE ON scenario_transitions BEGIN SELECT RAISE(ABORT,'Scenario journal is immutable'); END;
    CREATE TRIGGER IF NOT EXISTS scenario_journal_immutable_delete
      BEFORE DELETE ON scenario_transitions BEGIN SELECT RAISE(ABORT,'Scenario journal is immutable'); END;
    """)

def supervisor(bot,actor):
    if actor not in bot.admins or actor not in bot.supervisors:raise PermissionError('Supervisor required')

def save_graph(bot,actor,spec,revision=None):
    supervisor(bot,actor)
    graph=compile_graph(spec)
    # This first scenario has only the Kizinka playbook; other IDs are not yet supported.
    if graph.id!='kizinka_manual':raise ValueError('Unsupported scenario')
    db=bot.db
    with transaction(db):
        row=db.execute('SELECT status,revision FROM scenario_graphs WHERE graph_id=? AND version=?',(graph.id,graph.version)).fetchone()
        if row:
            if row[0]!='draft' or type(revision) is not int or row[1]!=revision:raise ValueError('Stale or published graph')
            db.execute('UPDATE scenario_graphs SET spec=?,digest=?,revision=revision+1,actor_id=? WHERE graph_id=? AND version=?',(canonical(spec),graph.digest,actor,graph.id,graph.version))
            revision+=1
        else:
            latest=db.execute('SELECT COALESCE(MAX(version),0) FROM scenario_graphs WHERE graph_id=?',(graph.id,)).fetchone()[0]
            if revision is not None or graph.version!=latest+1:raise ValueError('Expected next graph version')
            if db.execute("SELECT 1 FROM scenario_graphs WHERE graph_id=? AND status='draft'",(graph.id,)).fetchone():raise ValueError('Publish existing draft first')
            db.execute("INSERT INTO scenario_graphs(graph_id,version,digest,spec,status,actor_id) VALUES (?,?,?,?,'draft',?)",(graph.id,graph.version,graph.digest,canonical(spec),actor))
            revision=0
    return dict(graph_id=graph.id,version=graph.version,digest=graph.digest,revision=revision,status='draft')

def publish_graph(bot,actor,graph_id,version,revision,expected_digest):
    supervisor(bot,actor)
    if type(version) is not int or type(revision) is not int:raise ValueError('Invalid graph version')
    with transaction(bot.db):
        row=bot.db.execute("SELECT spec,digest FROM scenario_graphs WHERE graph_id=? AND version=? AND revision=? AND status='draft'",(graph_id,version,revision)).fetchone()
        if not row or row[1]!=expected_digest:raise ValueError('Stale graph draft')
        graph=compile_graph(json.loads(row[0]))
        if graph.digest!=expected_digest:raise ValueError('Graph integrity mismatch')
        bot.db.execute("UPDATE scenario_graphs SET status='published',actor_id=? WHERE graph_id=? AND version=?",(actor,graph_id,version))
    return dict(graph_id=graph_id,version=version,digest=expected_digest,status='published')

def graph_for(db,key):
    row=db.execute("SELECT spec FROM scenario_graphs WHERE digest=? AND status='published'",(key,)).fetchone()
    if not row:raise ValueError('Published graph unavailable')
    graph=compile_graph(json.loads(row[0]))
    if graph.digest!=key:raise ValueError('Graph integrity mismatch')
    return graph

def scope(bot,actor,deal):
    if actor not in bot.admins or type(deal) is not int:raise PermissionError('Deal not accessible')
    client=visible_deal(bot,deal,actor)[0]
    row=bot.db.execute('SELECT d.direction,d.stage,d.version,p.version FROM deals d JOIN profiles p ON p.client_id=d.client_id WHERE d.id=?',(deal,)).fetchone()
    if row[0]!='tours':raise ValueError('Kizinka requires a tours deal')
    return client,row

def refusal_epoch(db,client):
    return db.execute('SELECT COALESCE(MAX(id),0) FROM contact_restriction_events WHERE client_id=? AND blocked=1',(client,)).fetchone()[0]

def scenario_permission(bot,client):
    if getattr(bot,'audience_offline_enabled',False) is True:
        from audience_policy import permission
        return permission(bot,client)
    return effective_permission(bot.db,client) or 'unknown'

def attach(bot,actor,deal,expected_deal_version,graph_digest):
    if type(expected_deal_version) is not int:raise ValueError('Invalid deal version')
    with transaction(bot.db):
        client,row=scope(bot,actor,deal)
        if row[2]!=expected_deal_version or row[1] in ('won','lost'):raise ValueError('Stale or closed deal')
        if contact_blocked(bot.db,client) or scenario_permission(bot,client)!='granted':raise PermissionError('Explicit prospect consent required')
        if outbound_unresolved(bot,client):raise ValueError('Unresolved delivery')
        graph=graph_for(bot.db,graph_digest)
        latest=bot.db.execute("SELECT digest FROM scenario_graphs WHERE graph_id=? AND status='published' ORDER BY version DESC LIMIT 1",(graph.id,)).fetchone()
        if latest[0]!=graph_digest:raise ValueError('Use latest published graph for new instance')
        old=bot.db.execute('SELECT graph_digest FROM scenario_instances WHERE deal_id=?',(deal,)).fetchone()
        if old:raise ValueError('Scenario already attached; no implicit restart')
        bot.db.execute('INSERT INTO scenario_instances(deal_id,client_id,graph_digest,state,refusal_epoch) VALUES (?,?,?,?,?)',(deal,client,graph_digest,graph.initial,refusal_epoch(bot.db,client)))
    return dict(deal_id=deal,state=graph.initial,version=0,graph_digest=graph_digest)

def snapshot(bot,actor,deal,event,source_update=None):
    client,row=scope(bot,actor,deal)
    db=bot.db
    instance=db.execute('SELECT client_id,graph_digest,state,version,refusal_epoch FROM scenario_instances WHERE deal_id=?',(deal,)).fetchone()
    if not instance or instance[0]!=client:raise ValueError('Scenario unavailable')
    graph=graph_for(db,instance[1])
    epoch=refusal_epoch(db,client)
    permission=scenario_permission(bot,client)
    blocked=contact_blocked(db,client) or epoch>instance[4]
    unresolved=outbound_unresolved(bot,client)
    latest=db.execute("""SELECT c.update_id,i.state FROM update_context c JOIN inbox i ON i.update_id=c.update_id
      WHERE c.client_id=? AND c.direction='in' ORDER BY i.created_at DESC,c.update_id DESC LIMIT 1""",(client,)).fetchone()
    # Optional source is the exact current recorded inbound event, never arbitrary client text.
    if source_update is not None:
        if type(source_update) is not int or latest!=(source_update,'done'):raise ValueError('Source is not latest confirmed inbound event')
        if db.execute("SELECT 1 FROM scenario_transitions WHERE deal_id=? AND source_update=? AND action!='review'",(deal,source_update)).fetchone():raise ValueError('Source already processed')
    ctx=Context(permission,blocked,unresolved,row[1] in ('won','lost'))
    result=asdict(propose(graph,instance[2],event,ctx))
    if latest and latest[1]!='done' and result['action']=='draft':
        result.update(target=instance[2],action='review',template=None,reason='unresolved_inbound')
    envelope=dict(deal_id=deal,actor_id=actor,instance_version=instance[3],deal_version=row[2],profile_version=row[3],
                  refusal_epoch=epoch,latest_inbound=latest,source_update=source_update,context=asdict(ctx),proposal=result)
    return dict(**envelope,fingerprint=digest(envelope))

def preview(bot,actor,deal,event,source_update=None):
    with transaction(bot.db):
        return snapshot(bot,actor,deal,event,source_update)

def approve(bot,actor,deal,event,source_update,request_id,expected_fingerprint):
    if not isinstance(request_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}',request_id) or not isinstance(expected_fingerprint,str) or not re.fullmatch(r'[0-9a-f]{64}',expected_fingerprint):
        raise ValueError('Invalid approval identity')
    db=bot.db
    with transaction(db):
        client,_=scope(bot,actor,deal)
        previous=db.execute('SELECT actor_id,fingerprint,event,source_update,target_state,to_version,action FROM scenario_transitions WHERE deal_id=? AND request_id=?',(deal,request_id)).fetchone()
        if previous:
            if previous[:4]!=(actor,expected_fingerprint,event,source_update):raise ValueError('Conflicting request reuse')
            return dict(replayed=True,state=previous[4],version=previous[5],action=previous[6])
        current=snapshot(bot,actor,deal,event,source_update)
        if current['fingerprint']!=expected_fingerprint:raise ValueError('Stale recommendation; preview again')
        p=current['proposal'];version=current['instance_version']
        # A confirmed refusal is global and atomic with the scenario journal.
        # Merely previewing never changes contact restrictions.
        if event=='declined':
            set_contact(db,client,actor,True,'scenario_confirmed_refusal')
        target=p['target']
        if db.execute('UPDATE scenario_instances SET state=?,version=version+1 WHERE deal_id=? AND version=?',(target,deal,version)).rowcount!=1:
            raise ValueError('Stale scenario')
        db.execute("""INSERT INTO scenario_transitions(deal_id,actor_id,request_id,fingerprint,graph_digest,source_state,event,target_state,action,template_key,reason,source_update,from_version,to_version)
          VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(deal,actor,request_id,expected_fingerprint,p['graph_digest'],p['source'],event,target,p['action'],p['template'],p['reason'],source_update,version,version+1))
    # Approval is a recorded decision, not a delivery receipt. Never return send instructions on replay.
    return dict(replayed=False,state=target,version=version+1,action=p['action'])

def history(bot,actor,deal,before=None):
    scope(bot,actor,deal)
    if before is not None and (type(before) is not int or before<=0):raise ValueError('Invalid cursor')
    rows=bot.db.execute("""SELECT id,actor_id,source_state,event,target_state,action,template_key,reason,source_update,from_version,to_version,created_at
      FROM scenario_transitions WHERE deal_id=? AND (? IS NULL OR id<?) ORDER BY id DESC LIMIT 31""",(deal,before,before)).fetchall()
    keys=('id','actor_id','source','event','target','action','template','reason','source_update','from_version','to_version','created_at')
    return dict(items=[dict(zip(keys,r)) for r in rows[:30]],next_before=rows[29][0] if len(rows)>30 else None)


def seed_default(bot,actor):
    """Explicit supervisor action, atomic and idempotent. Never overwrite an edited graph."""
    from pathlib import Path
    supervisor(bot,actor)
    spec=json.loads(Path(__file__).with_name('scenarios').joinpath('kizinka_v1.json').read_text())
    graph=compile_graph(spec)
    with transaction(bot.db):
        if not bot.db.execute('SELECT 1 FROM scenario_graphs WHERE graph_id=?',(graph.id,)).fetchone():
            bot.db.execute("INSERT INTO scenario_graphs(graph_id,version,digest,spec,status,actor_id) VALUES (?,?,?,?,'published',?)",
                           (graph.id,graph.version,graph.digest,canonical(spec),actor))
    return {'ok':True}


def status(bot,actor,deal):
    with transaction(bot.db):
        client,row=scope(bot,actor,deal)
        db=bot.db
        instance=db.execute('SELECT client_id,graph_digest,state,version,refusal_epoch FROM scenario_instances WHERE deal_id=?',(deal,)).fetchone()
        latest=db.execute("SELECT digest,version FROM scenario_graphs WHERE graph_id='kizinka_manual' AND status='published' ORDER BY version DESC LIMIT 1").fetchone()
        permission=scenario_permission(bot,client)
        blocked=contact_blocked(db,client) or permission=='declined' or bool(instance and refusal_epoch(db,client)>instance[4])
        unresolved=outbound_unresolved(bot,client)
        closed=row[1] in ('won','lost')
        inbound=db.execute("""SELECT c.update_id,i.state FROM update_context c JOIN inbox i ON i.update_id=c.update_id
          WHERE c.client_id=? AND c.direction='in' ORDER BY i.created_at DESC,c.update_id DESC LIMIT 1""",(client,)).fetchone()
        if instance and instance[0]!=client:raise ValueError('Scenario identity mismatch')
        source=None
        if inbound and inbound[1]=='done' and not db.execute("SELECT 1 FROM scenario_transitions WHERE deal_id=? AND source_update=? AND action!='review'",(deal,inbound[0])).fetchone():
            source=inbound[0]
        return dict(instance=dict(state='stopped' if blocked else instance[2],stored_state=instance[2],version=instance[3],graph_digest=instance[1],graph_version=graph_for(db,instance[1]).version) if instance else None,
                    latest=dict(digest=latest[0],version=latest[1]) if latest else None,
                    can_attach=bool(not instance and latest and permission=='granted' and not blocked and not unresolved and not closed),
                    can_seed=bool(actor in bot.supervisors and not db.execute("SELECT 1 FROM scenario_graphs WHERE graph_id='kizinka_manual'").fetchone()),
                    permission=permission,blocked=blocked,unresolved=unresolved,closed=closed,deal_version=row[2],profile_version=row[3],source_update=source,
                    latest_inbound=inbound,inbound_pending=bool(inbound and inbound[1]!='done'),history=history(bot,actor,deal) if instance else {'items':[],'next_before':None})


def api(bot,actor,op,data):
    if not getattr(bot,'scenarios_enabled',False):raise PermissionError('Scenario feature disabled')
    if op=='scenario_analytics':
        from scenario_analytics import report
        return report(bot,actor,data.get('version'))
    if op=='scenario_seed':return seed_default(bot,actor)
    if op=='scenario_graph_editor':return graph_editor(bot,actor)
    if op=='scenario_graph_save':return save_graph(bot,actor,data.get('spec'),data.get('revision'))
    if op=='scenario_graph_simulate':return graph_simulation(bot,actor,data.get('spec'),data.get('events'),data.get('permission'),data.get('blocked'),data.get('unresolved'),data.get('closed'))
    if op=='scenario_graph_publish':return publish_checked(bot,actor,data.get('version'),data.get('revision'),data.get('digest'),data.get('simulation'))
    deal=data.get('id')
    if op=='scenario_status':return status(bot,actor,deal)
    if op=='scenario_classify':
        from scenario_intent import classify
        # The operator supplies text explicitly; never retrieve or persist Telegram content.
        with transaction(bot.db):
            client,_=scope(bot,actor,deal)
            if not bot.db.execute('SELECT 1 FROM scenario_instances WHERE deal_id=? AND client_id=?',(deal,client)).fetchone():
                raise ValueError('Scenario unavailable')
            result=classify(data.get('text'))
        return result
    if op=='scenario_attach':return attach(bot,actor,deal,data.get('version'),data.get('graph_digest'))
    if op=='scenario_history':return history(bot,actor,deal,data.get('before'))
    if op=='scenario_preview':
        result=preview(bot,actor,deal,data.get('event'),data.get('source_update'))
        template=result['proposal']['template']
        if template:
            from commerce import KIZINKA_PLAYBOOK
            key,name,guide,text=next(t for t in KIZINKA_PLAYBOOK if t[0]==template)
            result['draft']=dict(name=name,guide=guide,text=text)
        else:result['draft']=None
        return result
    if op=='scenario_approve':return approve(bot,actor,deal,data.get('event'),data.get('source_update'),data.get('request_id'),data.get('fingerprint'))
    raise ValueError('Unknown scenario operation')


def graph_editor(bot,actor):
    supervisor(bot,actor)
    rows=bot.db.execute("SELECT version,digest,status,revision,spec FROM scenario_graphs WHERE graph_id='kizinka_manual' ORDER BY version DESC LIMIT 50").fetchall()
    from commerce import KIZINKA_PLAYBOOK
    from scenario_spike import TEMPLATES, EVENTS, GUARDED_EVENTS
    return dict(versions=[dict(version=v,digest=h,status=s,revision=r) for v,h,s,r,_ in rows],
                current=dict(version=rows[0][0],digest=rows[0][1],status=rows[0][2],revision=rows[0][3],spec=json.loads(rows[0][4])) if rows else None,
                templates=[dict(key=k,name=n) for k,n,_,_ in KIZINKA_PLAYBOOK if k in TEMPLATES],
                events=sorted(EVENTS-GUARDED_EVENTS),simulation_events=sorted(EVENTS))


def graph_simulation(bot,actor,spec,events,permission,blocked,unresolved,closed):
    supervisor(bot,actor)
    from scenario_spike import simulate, EVENTS
    graph=compile_graph(spec)
    if graph.id!='kizinka_manual':raise ValueError('Unsupported scenario')
    if not isinstance(events,list) or not 1<=len(events)<=40 or any(not isinstance(x,str) or x not in EVENTS for x in events):
        raise ValueError('Choose 1–40 known events')
    ctx=Context(permission,blocked,unresolved,closed)
    trace=simulate(graph,events,ctx)
    return dict(digest=graph.digest,trace=[asdict(x) for x in trace],states=len(graph.states),edges=len(graph.edges))


def publish_checked(bot,actor,version,revision,expected_digest,simulation):
    supervisor(bot,actor)
    from scenario_spike import EVENTS
    row=bot.db.execute("SELECT spec,digest FROM scenario_graphs WHERE graph_id='kizinka_manual' AND version=? AND revision=? AND status='draft'",(version,revision)).fetchone()
    if not row or row[1]!=expected_digest:raise ValueError('Stale graph draft')
    graph=compile_graph(json.loads(row[0]))
    if graph.digest!=expected_digest:raise ValueError('Graph integrity mismatch')
    if propose(graph,graph.initial,'begin',Context(permission='granted')).action!='draft':raise ValueError('Initial transition failed')
    if not isinstance(simulation,dict) or set(simulation)!={'events','permission','blocked','unresolved','closed'}:
        raise ValueError('Simulation required')
    graph_simulation(bot,actor,json.loads(row[0]),**simulation)
    # Every state/event must honor hard guards independently of editable edges.
    for state in graph.states:
        for event in EVENTS:
            if propose(graph,state,event,Context(permission='granted',contact_blocked=True)).action!='stop':raise ValueError('Stop guard failed')
            if propose(graph,state,event,Context()).action=='draft':raise ValueError('Consent guard failed')
            if propose(graph,state,event,Context(permission='granted',delivery_unknown=True)).action=='draft':raise ValueError('Delivery guard failed')
            if propose(graph,state,event,Context(permission='granted',deal_closed=True)).action=='draft':raise ValueError('Closed deal guard failed')
    return publish_graph(bot,actor,graph.id,version,revision,expected_digest)
