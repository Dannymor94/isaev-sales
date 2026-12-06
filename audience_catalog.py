"""Bounded offline supervisor catalog projection; no production API or transport."""
from audience import guard, transaction, source_key
from audience_evidence import latest
from audience_onboarding import check_scope
from prospects import effective_permission

MAX_PILOT=500
PAGE=30

def catalog(bot,actor,search='',source=None,tour=None,consent=None,offset=0):
    guard(bot,actor)
    if not isinstance(search,str) or len(search)>120 or type(offset) is not int or offset<0:
        raise ValueError('Invalid search or offset')
    if source is not None:source_key(source)
    if tour is not None:source_key(tour)
    if consent not in (None,'unknown','granted','revoked','blocked'):
        raise ValueError('Invalid consent filter')
    ids=sorted(bot.testers)
    if len(ids)>MAX_PILOT:raise ValueError('Pilot catalog exceeds bounded scope')
    with transaction(bot.db):
        sources=[dict(id=k,label=v) for k,v in bot.db.execute('SELECT source_id,label FROM audience_sources ORDER BY label,source_id')]
        tours=[dict(id=k,label=v) for k,v in bot.db.execute('SELECT tour_id,label FROM audience_tours ORDER BY label,tour_id')]
        if source is not None and not any(s['id']==source for s in sources):raise ValueError('Unknown source')
        if tour is not None and not any(t['id']==tour for t in tours):raise ValueError('Unknown tour')
        rows=[]
        if ids:
            marks=','.join('?' for _ in ids)
            for target,name,legacy,direction in bot.db.execute(f"""SELECT target_id,name,source,direction FROM prospects
                WHERE target_id IN ({marks}) ORDER BY created_at DESC,target_id DESC""",ids):
                ss=[dict(id=k,label=v) for k,v in bot.db.execute("""SELECT s.source_id,s.label FROM audience_attribution a
                    JOIN audience_sources s ON s.source_id=a.source_id WHERE a.target_id=? ORDER BY s.label,s.source_id""",(target,))]
                tt=[dict(id=k,label=v) for k,v in bot.db.execute("""SELECT t.tour_id,t.label FROM audience_participation p
                    JOIN audience_tours t ON t.tour_id=p.tour_id WHERE p.target_id=? AND NOT EXISTS (SELECT 1 FROM audience_participation_retractions x WHERE x.target_id=p.target_id AND x.tour_id=p.tour_id) ORDER BY t.label,t.tour_id""",(target,))]
                retracted=[r[0] for r in bot.db.execute('SELECT tour_id FROM audience_participation_retractions WHERE target_id=? ORDER BY tour_id',(target,))]
                version,decision=latest(bot.db,target)
                permission=effective_permission(bot.db,target)
                try:check_scope(bot,target);blocked=False
                except PermissionError:blocked=True
                state='blocked' if blocked else decision
                if consent is not None and state!=consent:continue
                if source is not None and not any(s['id']==source for s in ss):continue
                if tour is not None and not any(t['id']==tour for t in tt):continue
                haystack=' '.join([str(target),name,legacy]+[s['label'] for s in ss]+[t['label'] for t in tt])
                if search.strip().casefold() not in haystack.casefold():continue
                linked=bool(bot.db.execute('SELECT 1 FROM profiles WHERE client_id=?',(target,)).fetchone())
                rows.append(dict(target_id=target,name=name,legacy_source=legacy,direction=direction,
                                 sources=ss,tours=tt,retracted_tour_ids=retracted,consent=state,consent_decision=decision,consent_version=version,legacy_permission=permission,
                                 eligible_for_review=not blocked and decision=='granted' and permission=='granted',
                                 linked_to_crm=linked,send_authorized=False))
        return dict(items=rows[offset:offset+PAGE],total=len(rows),offset=offset,limit=PAGE,
                    sources=sources,tours=tours)
