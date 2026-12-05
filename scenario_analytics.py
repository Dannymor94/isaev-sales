"""Read-only, supervisor-only scenario cohort metrics. No text or identities returned."""
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from scenario_store import supervisor, transaction, graph_for

# Bound the synchronous single-worker report. Never silently truncate a cohort.
MAX_INSTANCES=5000
MAX_TRANSITIONS=100000
IDLE_DAYS=7

def report(bot,actor,version=None):
    supervisor(bot,actor)
    if version is not None and (type(version) is not int or version<1):
        raise ValueError('Invalid graph version')
    db=bot.db
    now=datetime.now(timezone.utc)
    cutoff=(now-timedelta(days=IDLE_DAYS)).strftime('%Y-%m-%d %H:%M:%S')
    with transaction(db):
        versions=[r[0] for r in db.execute("SELECT version FROM scenario_graphs WHERE graph_id='kizinka_manual' AND status='published' ORDER BY version DESC")]
        if version is not None and version not in versions:raise ValueError('Unknown published version')
        rows=db.execute("""SELECT i.deal_id,i.client_id,i.graph_digest,i.state,i.created_at,i.refusal_epoch,
              d.stage,g.version,COALESCE(c.blocked,0),
              COALESCE((SELECT permission FROM prospects WHERE target_id=i.client_id),'unknown'),
              COALESCE((SELECT MAX(id) FROM contact_restriction_events WHERE client_id=i.client_id AND blocked=1),0)
          FROM scenario_instances i JOIN deals d ON d.id=i.deal_id AND d.client_id=i.client_id
          JOIN profiles p ON p.client_id=i.client_id
          JOIN scenario_graphs g ON g.digest=i.graph_digest
          LEFT JOIN contact_restrictions c ON c.client_id=i.client_id
          WHERE d.direction='tours' AND g.graph_id='kizinka_manual' AND g.status='published'
            AND (? IS NULL OR g.version=?)
          ORDER BY i.deal_id""",(version,version))
        cohort={}
        for deal,client,graph,state,created,epoch,stage,ver,blocked,permission,last_refusal in rows:
            if client not in bot.testers:continue
            if len(cohort)>=MAX_INSTANCES:raise ValueError('Analytics cohort exceeds pilot limit; filter by version')
            effective_stop=state=='stopped' or blocked or permission=='declined' or last_refusal>epoch
            cohort[deal]=dict(graph=graph,state='stopped' if effective_stop else state,stage=stage,
                              version=ver,last=created,blocked=bool(effective_stop),paid=0)
        # Stream history for the authorized cohort only; do not collect raw IDs in response.
        by_version={}
        reached=defaultdict(set)
        edge_deals=defaultdict(set)
        cache={}
        counts=Counter()
        reasons=Counter()
        for deal,x in cohort.items():
            ver=x['version']
            if x['graph'] not in cache:cache[x['graph']]=graph_for(db,x['graph'])
            graph=cache[x['graph']]
            reached[(ver,graph.initial)].add(deal)
            by_version.setdefault(ver,dict(version=ver,instances=0,won=0,lost=0,open=0,paid_rub=0,draft=0,review=0,stop=0))
            b=by_version[ver];b['instances']+=1
            b[x['stage'] if x['stage'] in ('won','lost') else 'open']+=1
        # Chunk IN lists for SQLite versions with 999 variable limit.
        ids=list(cohort)
        total_history=0
        edge_events=Counter()
        for offset in range(0,len(ids),400):
            chunk=ids[offset:offset+400]
            marks=','.join('?' for _ in chunk)
            for deal,paid in db.execute(f'SELECT deal_id,SUM(amount_rub) FROM payment_entries WHERE deal_id IN ({marks}) GROUP BY deal_id',chunk):
                cohort[deal]['paid']=paid
            for deal,source,target,action,reason,created in db.execute(f"""SELECT deal_id,source_state,target_state,action,reason,created_at
                    FROM scenario_transitions WHERE deal_id IN ({marks}) ORDER BY id""",chunk):
                total_history+=1
                if total_history>MAX_TRANSITIONS:raise ValueError('Analytics history exceeds pilot limit; filter by version')
                x=cohort[deal];ver=x['version'];b=by_version[ver]
                counts[action]+=1;b[action]+=1
                if action=='review':reasons[reason]+=1
                x['last']=max(x['last'],created)
                reached[(ver,source)].add(deal)
                reached[(ver,target)].add(deal)
                if action=='draft' and source!=target:
                    key=(ver,source,target)
                    edge_events[key]+=1;edge_deals[key].add(deal)
        current=Counter();idle=Counter();stages=Counter()
        for deal,x in cohort.items():
            ver=x['version'];state=x['state']
            current[(ver,state)]+=1
            stages[x['stage']]+=1
            by_version[ver]['paid_rub']+=x['paid']
            # This is time since last recorded decision or attachment, not client silence.
            if x['stage'] not in ('won','lost') and not x['blocked'] and x['last']<=cutoff:
                idle[(ver,state)]+=1
        # Effective current stop includes external refusal even if no scenario stop was journaled.
        # It is kept separate from historical reached and recorded stop decisions.
        states=[dict(version=v,state=s,current=current[(v,s)],reached=len(reached[(v,s)]),idle=idle[(v,s)])
                for v,s in sorted(set(current)|set(reached))]
        edges=[dict(version=v,source=a,target=b,decisions=n,distinct_deals=len(edge_deals[(v,a,b)]),
                    source_reached=len(reached[(v,a)])) for (v,a,b),n in sorted(edge_events.items())]
        return dict(version=version,versions=versions,as_of=now.isoformat(timespec='seconds'),
                    instances=len(cohort),draft=counts['draft'],review=counts['review'],stop=counts['stop'],
                    effective_stopped=sum(x['blocked'] for x in cohort.values()),
                    won=stages['won'],lost=stages['lost'],open=len(cohort)-stages['won']-stages['lost'],
                    paid_rub=sum(x['paid'] for x in cohort.values()),idle_days=IDLE_DAYS,idle=sum(idle.values()),
                    states=states,edges=edges,review_reasons=dict(sorted(reasons.items())),
                    by_version=[by_version[v] for v in sorted(by_version,reverse=True)])
