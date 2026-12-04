"""Exact client workspace. All reads and writes scoped to the current operator.
No message text is copied from Telegram. Staff notes are append-only.
"""
from stable import contact_blocked

PAGE=40
HISTORY_PAGE=30


def migrate_workspace(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS client_notes(
      id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL REFERENCES clients(id),
      actor_id INTEGER NOT NULL, note TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    CREATE INDEX IF NOT EXISTS client_note_client ON client_notes(client_id,id);
    """)


def profile(bot,actor,uid):
    if actor not in bot.admins or type(uid) is not int or uid not in bot.testers:
        raise PermissionError('Client not accessible')
    row=bot.db.execute("""SELECT p.display_name,p.username,p.owner_id,p.version,c.source,c.interest
      FROM profiles p JOIN clients c ON c.id=p.client_id WHERE p.client_id=?""",(uid,)).fetchone()
    if not row or (actor not in bot.supervisors and row[2]!=actor):
        raise PermissionError('Client not accessible')
    return row


def page_args(search,offset):
    if not isinstance(search,str) or len(search)>120 or type(offset) is not int or offset<0:
        raise ValueError('Invalid page')


def directory(bot,actor,search='',offset=0):
    if actor not in bot.admins:raise PermissionError('Operator required')
    page_args(search,offset)
    query=search.strip().casefold()
    rows=[];total=0
    for uid,name,user,owner,source,count in bot.db.execute("""SELECT p.client_id,p.display_name,p.username,p.owner_id,c.source,
        (SELECT COUNT(*) FROM deals d WHERE d.client_id=p.client_id AND (? OR d.owner_id=?))
        FROM profiles p JOIN clients c ON c.id=p.client_id
        WHERE (? OR p.owner_id=?) ORDER BY p.client_id DESC""",(actor in bot.supervisors,actor,actor in bot.supervisors,actor)):
        if uid not in bot.testers or (query and query not in f'{uid} {name} @{user} {source}'.casefold()):continue
        total+=1
        if total<=offset or len(rows)>=PAGE:continue
        rows.append(dict(client_id=uid,name=name,username=user,owner_id=owner,source=source,deal_count=count,contact_blocked=contact_blocked(bot.db,uid)))
    return {'items':rows,'total':total,'offset':offset,'limit':PAGE}


def note_add(bot,actor,uid,version,note):
    if type(version) is not int or not isinstance(note,str) or not note.strip() or len(note)>1000:
        raise ValueError('Invalid note')
    with bot.db:
        row=profile(bot,actor,uid)
        if row[3]!=version:raise ValueError('Stale profile')
        cur=bot.db.execute('UPDATE profiles SET version=version+1 WHERE client_id=? AND version=?',(uid,version))
        if cur.rowcount!=1:raise ValueError('Stale profile')
        bot.db.execute('INSERT INTO client_notes(client_id,actor_id,note) VALUES (?,?,?)',(uid,actor,note.strip()))
    return {'version':version+1}


def history(bot,actor,uid,offset=0):
    profile(bot,actor,uid)
    page_args('',offset)
    db=bot.db
    sup=actor in bot.supervisors
    # Deal history observes both the current profile owner and per-deal owner.
    # Previous owners cannot access a transferred profile.
    params={'uid':uid,'actor':actor,'sup':int(sup),'limit':HISTORY_PAGE+1,'offset':offset}
    sql="""WITH allowed AS (SELECT id FROM deals WHERE client_id=:uid AND (:sup OR owner_id=:actor)),
    timeline AS (
      SELECT 'note' kind,id seq,created_at stamp,actor_id actor,NULL deal,note detail,NULL extra FROM client_notes WHERE client_id=:uid
      UNION ALL SELECT 'stage',e.id,e.created_at,e.actor_id,e.deal_id,e.new_stage,e.old_stage FROM deal_events e JOIN allowed a ON a.id=e.deal_id
      UNION ALL SELECT 'correction',e.id,e.created_at,e.actor_id,e.deal_id,e.reason,e.old_stage FROM deal_corrections e JOIN allowed a ON a.id=e.deal_id
      UNION ALL SELECT 'task',e.id,e.created_at,e.actor_id,e.deal_id,e.action,e.due_date FROM next_action_events e JOIN allowed a ON a.id=e.deal_id
      UNION ALL SELECT 'terms',e.id,e.created_at,e.actor_id,e.deal_id,e.product_name,CAST(e.price_rub AS TEXT) FROM deal_term_events e JOIN allowed a ON a.id=e.deal_id
      UNION ALL SELECT 'payment',e.id,e.created_at,e.actor_id,e.deal_id,e.note,CAST(e.amount_rub AS TEXT) FROM payment_entries e JOIN allowed a ON a.id=e.deal_id
      UNION ALL SELECT 'classification',e.id,e.created_at,e.actor_id,e.deal_id,e.new_direction,e.old_direction FROM deal_classification_events e JOIN allowed a ON a.id=e.deal_id
      UNION ALL SELECT 'followup',e.id,e.created_at,e.actor_id,e.deal_id,e.kind,e.due_at FROM followup_events e JOIN allowed a ON a.id=e.deal_id
      UNION ALL SELECT 'owner',id,created_at,actor_id,NULL,CAST(new_owner AS TEXT),CAST(old_owner AS TEXT) FROM ownership_events WHERE client_id=:uid
      UNION ALL SELECT 'restriction',id,created_at,actor_id,NULL,CAST(blocked AS TEXT),reason FROM contact_restriction_events WHERE client_id=:uid
      UNION ALL SELECT 'prospect',id,created_at,actor_id,NULL,note,kind FROM prospect_events WHERE target_id=:uid AND :sup
      UNION ALL SELECT 'invitation',e.id,e.created_at,e.actor_id,NULL,e.state,NULL FROM invitation_events e JOIN invitations i ON i.id=e.invitation_id WHERE i.target_id=:uid AND :sup
      UNION ALL SELECT 'message',e.update_id,i.created_at,e.operator_id,NULL,e.kind,e.direction FROM events e JOIN inbox i ON i.update_id=e.update_id WHERE e.client_id=:uid
      UNION ALL SELECT 'reply_review',update_id,reviewed_at,actor_id,NULL,note,NULL FROM reply_reviews WHERE client_id=:uid
    )
    SELECT kind,seq,stamp,actor,deal,detail,extra FROM timeline ORDER BY stamp DESC,kind DESC,seq DESC LIMIT :limit OFFSET :offset"""
    result=db.execute(sql,params).fetchall()
    return {'items':[dict(kind=k,id=i,created_at=s,actor_id=a,deal_id=d,detail=n,extra=x) for k,i,s,a,d,n,x in result[:HISTORY_PAGE]],
            'offset':offset,'limit':HISTORY_PAGE,'has_more':len(result)>HISTORY_PAGE}


def detail(bot,actor,uid,deal_offset=0,history_offset=0):
    name,user,owner,version,source,interest=profile(bot,actor,uid)
    page_args('',deal_offset)
    page_args('',history_offset)
    db=bot.db
    sup=actor in bot.supervisors
    # The existing CRM registry is the canonical projection for deal fields.
    from crm import registry
    deals=registry(bot,actor,client_id=uid,offset=deal_offset,limit=PAGE)
    topic=db.execute("SELECT thread_id,state,card_state FROM client_topics WHERE chat_id=? AND client_id=?",(bot.admin_chat,uid)).fetchone()
    link=None
    if topic and topic[1]=='ready' and topic[0] and bot.forum and str(bot.admin_chat).startswith('-100'):
        link=f'https://t.me/c/{str(bot.admin_chat)[4:]}/{topic[0]}'
    waiting=db.execute('SELECT waiting_since,last_received FROM reply_queue WHERE client_id=?',(uid,)).fetchone()
    prospect=None
    if sup:
        row=db.execute('SELECT name,source,direction,permission FROM prospects WHERE target_id=?',(uid,)).fetchone()
        if row:
            from prospects import effective_permission
            prospect=dict(name=row[0],source=row[1],direction=row[2],permission=effective_permission(db,uid))
    return dict(client_id=uid,name=name,username=user,owner_id=owner,profile_version=version,source=source,interest=interest,
      contact_blocked=contact_blocked(db,uid),topic_url=link,topic_state=topic[1] if topic else None,
      waiting_since=waiting[0] if waiting else None,prospect=prospect,
      deals=deals['deals'],deal_total=deals['total'],deal_offset=deal_offset,deal_limit=PAGE,
      paid_total_rub=deals['paid_total_rub'],history=history(bot,actor,uid,history_offset))
