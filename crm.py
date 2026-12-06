"""Small CRM contract, independent of any external provider.
Mini App authentication only; no public data access, no external CRM credentials.
"""
import hashlib
import hmac
import json
import time
import secrets
from urllib.parse import parse_qsl
from core import DIRECTIONS, DEAL_DIRECTIONS, STAGES, change_stage
from topics import claim, refresh_deal_card, refresh_card, recover_confirmed_topic, recover_confirmed_card
from sales import today, set_next_action, classify_general, reopen_deal
import first_touch
import commerce
import stable
import prospects
import workspace


class CRMAuthError(PermissionError):
    pass


def authenticate(init_data, token, admins, now=None):
    if not isinstance(init_data,str) or not 1<=len(init_data)<=8192:
        raise CRMAuthError('Missing Telegram authorization')
    try:
        pairs=parse_qsl(init_data,strict_parsing=True,max_num_fields=32)
        values=dict(pairs)
        if len(values)!=len(pairs): raise ValueError()
        supplied=values.pop('hash')
        if len(supplied)!=64: raise ValueError()
        check='\n'.join(f'{k}={v}' for k,v in sorted(values.items()))
        secret=hmac.digest(b'WebAppData',token.encode(),'sha256')
        expected=hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(supplied,expected): raise ValueError()
        age=(time.time() if now is None else now)-int(values['auth_date'])
        if age < -30 or age > 900: raise ValueError()
        actor=json.loads(values['user'])['id']
        if type(actor) is not int or actor not in admins: raise ValueError()
        return actor
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        raise CRMAuthError('Invalid Telegram authorization') from None


SESSION_MAX_AGE=2*60*60
SESSION_IDLE=30*60
SESSION_LIMIT=128
SESSION_PER_ACTOR=4


def _sessions(bot):
    if not hasattr(bot,'crm_sessions'):bot.crm_sessions={}
    return bot.crm_sessions


def _prune(bot,now):
    sessions=_sessions(bot)
    for key,(actor,created,last) in list(sessions.items()):
        if actor not in bot.admins or now-created>=SESSION_MAX_AGE or now-last>=SESSION_IDLE:
            del sessions[key]
    return sessions


def start_session(bot,token,init_data):
    actor=authenticate(init_data,token,bot.admins)
    now=time.monotonic()
    sessions=_prune(bot,now)
    own=sorted((created,key) for key,(uid,created,last) in sessions.items() if uid==actor)
    while len(own)>=SESSION_PER_ACTOR:
        _,key=own.pop(0);del sessions[key]
    if len(sessions)>=SESSION_LIMIT:raise ValueError('Too many sessions')
    secret=secrets.token_urlsafe(32)
    key=hashlib.sha256(secret.encode()).hexdigest()
    sessions[key]=(actor,now,now)
    return {'session':secret,'max_age':SESSION_MAX_AGE,'idle_timeout':SESSION_IDLE}


def session_actor(bot,secret,*,end=False):
    if not isinstance(secret,str) or len(secret)!=43 or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_' for c in secret):
        raise CRMAuthError('Invalid CRM session')
    now=time.monotonic()
    sessions=_prune(bot,now)
    key=hashlib.sha256(secret.encode()).hexdigest()
    row=sessions.get(key)
    if not row:raise CRMAuthError('CRM session expired')
    actor,created,last=row
    if end:del sessions[key]
    else:sessions[key]=(actor,created,now)
    return actor


def visible_deal(bot, deal, actor):
    row=bot.db.execute("""SELECT d.client_id,p.owner_id,d.owner_id FROM deals d JOIN profiles p ON p.client_id=d.client_id WHERE d.id=?""",(deal,)).fetchone()
    if not row or row[0] not in bot.testers:
        raise PermissionError('Deal not accessible')
    if actor not in bot.supervisors and (row[1]!=actor or row[2]!=actor):
        raise PermissionError('Deal not accessible')
    return row


def registry(bot, actor, direction='all', stage='all', search='', work='all', deal_id=None, *, client_id=None, offset=0, limit=500):
    if actor not in bot.admins: raise PermissionError('Unauthorized operator')
    if direction!='all' and direction not in DEAL_DIRECTIONS: raise ValueError('Unknown direction')
    if stage!='all' and stage not in STAGES: raise ValueError('Unknown stage')
    if not isinstance(search,str) or len(search)>120: raise ValueError('Invalid search')
    if work not in ('all','due','today','overdue','followup'): raise ValueError('Invalid work filter')
    if deal_id is not None:
        if type(deal_id) is not int or deal_id<=0:raise ValueError('Invalid deal ID')
        visible_deal(bot,deal_id,actor)
    if client_id is not None:workspace.profile(bot,actor,client_id)
    if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=500:raise ValueError('Invalid page')
    business_date=today()
    due_count=0
    overdue_count=0
    followup_due_count=0
    from audience_policy import enabled as audience_restricted
    restricted=audience_restricted(bot)
    now_local=stable.business_now().isoformat(timespec='minutes')[:16]
    potential=0
    paid_total=0
    unknown_price=0
    query=search.strip().casefold()
    records=[]
    counts={s:0 for s in STAGES}
    total=0
    rows=bot.db.execute("""SELECT d.id,d.client_id,d.direction,d.product_key,d.stage,d.version,d.owner_id,p.display_name,p.username,p.owner_id,t.thread_id,p.version,a.action,a.due_date,terms.product_name,terms.price_rub,COALESCE(pay.paid,0),fd.text,fd.due_at,COALESCE(cr.blocked,0),t.state,t.card_state
      FROM deals d JOIN profiles p ON p.client_id=d.client_id
      LEFT JOIN client_topics t ON t.client_id=d.client_id AND t.chat_id=?
      LEFT JOIN contact_restrictions cr ON cr.client_id=d.client_id
      LEFT JOIN deal_next_actions a ON a.deal_id=d.id
      LEFT JOIN deal_terms terms ON terms.deal_id=d.id
      LEFT JOIN followup_drafts fd ON fd.deal_id=d.id
      LEFT JOIN (SELECT deal_id,SUM(amount_rub) AS paid FROM payment_entries GROUP BY deal_id) pay ON pay.deal_id=d.id
      WHERE (?='all' OR d.direction=?) AND (? IS NULL OR d.id=?) AND (? IS NULL OR d.client_id=?) ORDER BY d.id DESC""",(bot.admin_chat,direction,direction,deal_id,deal_id,client_id,client_id))
    for deal,client,direction,product,current,version,owner,name,username,client_owner,thread,profile_version,action,due,product_name,price,paid,draft,draft_due,blocked,topic_state,card_state in rows:
        if client not in bot.testers: continue
        if actor not in bot.supervisors and (owner!=actor or client_owner!=actor): continue
        haystack=f'{name} @{username} {client} {deal} {product_name or product}'.casefold()
        if query and query not in haystack: continue
        is_due=bool(not blocked and due and due<=business_date and current not in ('won','lost'))
        draft_ready=bool(not restricted and not blocked and draft_due and draft_due<=now_local and current not in ('won','lost'))
        followup_due_count+=int(draft_ready)
        if work=='followup' and not draft_ready:continue
        due_count+=int(is_due)
        overdue=bool(is_due and due<business_date)
        overdue_count+=int(overdue)
        if work=='due' and not is_due: continue
        if work=='overdue' and not overdue: continue
        if work=='today' and (not is_due or overdue): continue
        counts[current]+=1
        if stage!='all' and stage!=current: continue
        total+=1
        paid_total+=paid
        if current not in ('won','lost','deferred'):
            if price is None: unknown_price+=1
            else: potential+=price-paid
        if total<=offset or len(records)>=limit: continue
        link=None
        if bot.forum and topic_state=='ready' and thread and str(bot.admin_chat).startswith('-100'):
            link=f'https://t.me/c/{str(bot.admin_chat)[4:]}/{thread}'
        records.append(dict(id=deal,client_id=client,direction=direction,product=product,stage=current,version=version,owner_id=owner,name=name,username=username,topic_url=link,profile_version=profile_version,next_action=action or '',due_date=due or '',is_due=is_due,product_name=product_name or '',price_rub=price,paid_rub=paid,balance_rub=None if price is None else price-paid,followup_text='' if restricted else (draft or ''),followup_due=draft_due or '',followup_ready=draft_ready,contact_blocked=bool(blocked),topic_state=topic_state,card_state=card_state))
    return {'deals':records,'limit':limit,'offset':offset,'total':total,'counts':counts,'due_count':due_count,'overdue_count':overdue_count,'followup_due_count':followup_due_count,'now_local':now_local,'potential_rub':potential,'paid_total_rub':paid_total,'unknown_price':unknown_price,'today':business_date,'stages':list(STAGES),'directions':dict(DIRECTIONS, **{'Общие обращения':'general'}),'supervisor':actor in bot.supervisors,'actor_id':actor,'scenarios_enabled':bool(getattr(bot,'scenarios_enabled',False)), 'audience_restricted':restricted, 'audience_enabled':actor in bot.supervisors and getattr(bot,'audience_offline_enabled',False) is True}


def dispatch(bot, token, data):
    if not isinstance(data,dict): raise ValueError('Invalid request')
    op=data.get('op')
    if op=='session_start':
        if 'session' in data:raise CRMAuthError('Fresh Telegram authorization required')
        return start_session(bot,token,data.get('init_data'))
    if op=='session_end':
        session_actor(bot,data.get('session'),end=True)
        return {'ok':True}
    # Legacy clients retain the original 15-minute signed-init-data flow.
    # An invalid supplied session must never fall back to init_data.
    actor=session_actor(bot,data['session']) if 'session' in data else authenticate(data.get('init_data'),token,bot.admins)
    if isinstance(op,str) and op.startswith('scenario_'):
        from scenario_store import api
        return api(bot,actor,op,data)
    if isinstance(op,str) and op.startswith('audience_'):
        from audience_api import dispatch_audience
        return dispatch_audience(bot,actor,op,data)
    if op=='list': return registry(bot,actor,data.get('direction','all'),data.get('stage','all'),data.get('search',''),data.get('work','all'),data.get('deal_id'))
    if op=='client_directory':return workspace.directory(bot,actor,data.get('search',''),data.get('offset',0))
    if op=='client_detail':return workspace.detail(bot,actor,data.get('client_id'),data.get('deal_offset',0),data.get('history_offset',0))
    if op=='client_note':return workspace.note_add(bot,actor,data.get('client_id'),data.get('profile_version'),data.get('note'))
    if op=='prospects':return prospects.registry(bot,actor,data.get('search',''),data.get('offset',0))
    if op=='prospect_create':return prospects.create(bot,actor,data)
    if op=='prospect_event':return prospects.update(bot,actor,data)
    if op=='prospect_invite':return prospects.invite(bot,actor,data)
    if op=='contact_stop':
        result=stable.stop_contact(bot,actor,data.get('client_id'),data.get('profile_version'))
        refresh_card(bot,data['client_id']);return result
    if op=='topic_recover':return recover_confirmed_topic(bot,actor,data.get('client_id'))
    if op=='card_recover':return recover_confirmed_card(bot,actor,data.get('client_id'))
    if op=='diagnostics':return stable.diagnostics(bot,actor)
    if op=='reply_queue': return stable.queue(bot,actor)
    if op=='reply_review': return stable.review_reply(bot,actor,data.get('client_id'),data.get('update_id'),data.get('note'))
    if op=='incidents': return stable.incidents(bot,actor)
    if op=='incident_review': return stable.review_incident(bot,actor,data.get('id'),data.get('note'))
    if op=='preferences': return stable.preferences(bot,actor)
    if op=='preferences_save': return stable.save_preferences(bot,actor,data.get('signature'),data.get('reminders'))
    if op in ('followup_save','followup_finish'):
        deal,version=data.get('id'),data.get('version')
        if type(deal) is not int or type(version) is not int:raise ValueError('Invalid deal version')
        visible_deal(bot,deal,actor)
        if op=='followup_save':version=stable.save_followup(bot,actor,deal,version,data.get('text'),data.get('due_at'))
        else:version=stable.finish_followup(bot,actor,deal,version,data.get('kind'))
        return {'version':version}
    if op=='catalog':
        from audience_policy import enabled
        return {'products':commerce.products(bot,actor),'templates':[] if enabled(bot) else commerce.templates(bot,actor),'preferences':stable.preferences(bot,actor)}
    if op=='kizinka_playbook':
        from audience_policy import enabled
        if enabled(bot):return {'items':[]}
        return commerce.kizinka_playbook(bot,actor)
    if op=='templates_admin':return {'items':commerce.templates(bot,actor,True)}
    if op=='template_save':return commerce.save_template(bot,actor,data)
    if op=='deal_reopen':
        version=reopen_deal(bot,actor,data.get('id'),data.get('version'),data.get('reason'))
        refresh_deal_card(bot,data['id']);return {'version':version}
    if op=='product_save':
        with bot.db:
            iid=commerce.save_product(bot,actor,data)
        return {'id':iid}
    if op=='deal_create':
        with bot.db:
            iid=commerce.create_deal(bot,actor,data.get('client_id'),data.get('direction'),data.get('product_id'))
        refresh_deal_card(bot,iid)
        return {'id':iid}
    if op in ('quote','payment'):
        deal,version=data.get('id'),data.get('version')
        if type(deal) is not int or type(version) is not int: raise ValueError('Invalid deal version')
        visible_deal(bot,deal,actor)
        with bot.db:
            if op=='quote':
                version=commerce.quote(bot.db,deal,version,actor,data.get('product_id'),data.get('price_rub'))
            else:
                version=commerce.add_payment(bot,deal,version,actor,data.get('amount_rub'),data.get('note'))
        refresh_deal_card(bot,deal)
        return {'version':version}
    if op=='invitations':
        return first_touch.registry(bot,actor)
    if op=='invite_copy':return first_touch.copy_draft(bot,actor,data.get('id'),data.get('version'))
    if op=='invite_prepare':
        with bot.db:
            iid=first_touch.prepare(bot,actor,data.get('target_id'),data.get('source'),data.get('direction'),data.get('permission'))
        return {'id':iid}
    if op=='invite_mark':
        with bot.db:
            version=first_touch.mark(bot,actor,data.get('id'),data.get('version'),data.get('state'))
        return {'version':version}
    if op=='stage':
        deal,version,stage=data.get('id'),data.get('version'),data.get('stage')
        if type(deal) is not int or type(version) is not int or stage not in STAGES: raise ValueError('Invalid stage operation')
        visible_deal(bot,deal,actor)
        with bot.db:
            version=change_stage(bot.db,deal,version,stage,actor,bot.admins,unrestricted=actor in bot.supervisors)
        refresh_deal_card(bot,deal)
        return {'version':version}
    if op in ('next_action','classify'):
        deal,version=data.get('id'),data.get('version')
        if type(deal) is not int or type(version) is not int: raise ValueError('Invalid deal operation')
        client=visible_deal(bot,deal,actor)[0]
        with bot.db:
            if op=='next_action':
                if data.get('action') and stable.contact_blocked(bot.db,client):raise PermissionError('Contact refused')
                version=set_next_action(bot.db,deal,version,actor,data.get('action'),data.get('due_date'))
            else:
                version=classify_general(bot.db,deal,version,actor,data.get('direction'))
        refresh_deal_card(bot,deal)
        return {'version':version}
    if op=='assign':
        deal,target,version,profile_version=data.get('id'),data.get('operator_id'),data.get('version'),data.get('profile_version')
        if any(type(v) is not int for v in (deal,target,version,profile_version)) or actor not in bot.supervisors:
            raise PermissionError('Assignment not allowed')
        row=visible_deal(bot,deal,actor)
        with bot.db:
            current=bot.db.execute('SELECT version,stage FROM deals WHERE id=?',(deal,)).fetchone()
            if current[0]!=version or current[1] in ('won','lost'): raise ValueError('Stale or closed deal')
            if bot.db.execute('SELECT version FROM profiles WHERE client_id=?',(row[0],)).fetchone()[0]!=profile_version: raise ValueError('Stale client version')
            claim(bot.db,row[0],actor,bot.admins,bot.supervisors,target)
        refresh_deal_card(bot,deal)
        return {'ok':True}
    raise ValueError('Unknown operation')
