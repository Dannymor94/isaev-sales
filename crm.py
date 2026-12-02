"""Small CRM contract, independent of any external provider.
Mini App authentication only; no public data access, no external CRM credentials.
"""
import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl
from core import DIRECTIONS, STAGES, change_stage
from topics import claim


def authenticate(init_data, token, admins, now=None):
    if not isinstance(init_data,str) or not 1<=len(init_data)<=8192:
        raise PermissionError('Missing Telegram authorization')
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
        raise PermissionError('Invalid Telegram authorization') from None


def visible_deal(bot, deal, actor):
    row=bot.db.execute("""SELECT d.client_id,p.owner_id,d.owner_id FROM deals d JOIN profiles p ON p.client_id=d.client_id WHERE d.id=?""",(deal,)).fetchone()
    if not row or row[0] not in bot.testers:
        raise PermissionError('Deal not accessible')
    if actor not in bot.supervisors and (row[1]!=actor or row[2]!=actor):
        raise PermissionError('Deal not accessible')
    return row


def registry(bot, actor, direction='all'):
    if actor not in bot.admins: raise PermissionError('Unauthorized operator')
    if direction!='all' and direction not in DIRECTIONS.values(): raise ValueError('Unknown direction')
    records=[]
    rows=bot.db.execute("""SELECT d.id,d.client_id,d.direction,d.product_key,d.stage,d.version,d.owner_id,p.display_name,p.username,p.owner_id,t.thread_id
      FROM deals d JOIN profiles p ON p.client_id=d.client_id
      LEFT JOIN client_topics t ON t.client_id=d.client_id AND t.chat_id=? AND t.state='ready'
      WHERE (?='all' OR d.direction=?) ORDER BY d.id DESC""",(bot.admin_chat,direction,direction))
    for deal,client,direction,product,stage,version,owner,name,username,client_owner,thread in rows:
        if client not in bot.testers: continue
        if actor not in bot.supervisors and (owner!=actor or client_owner!=actor): continue
        link=None
        if thread and str(bot.admin_chat).startswith('-100'):
            link=f'https://t.me/c/{str(bot.admin_chat)[4:]}/{thread}'
        records.append(dict(id=deal,client_id=client,direction=direction,product=product,stage=stage,version=version,owner_id=owner,name=name,username=username,topic_url=link))
        if len(records)>=500: break
    return {'deals':records,'limit':500,'stages':list(STAGES),'directions':DIRECTIONS,'supervisor':actor in bot.supervisors}


def dispatch(bot, token, data):
    if not isinstance(data,dict): raise ValueError('Invalid request')
    actor=authenticate(data.get('init_data'),token,bot.admins)
    op=data.get('op')
    if op=='list': return registry(bot,actor,data.get('direction','all'))
    if op=='stage':
        deal,version,stage=data.get('id'),data.get('version'),data.get('stage')
        if type(deal) is not int or type(version) is not int or stage not in STAGES: raise ValueError('Invalid stage operation')
        visible_deal(bot,deal,actor)
        with bot.db:
            version=change_stage(bot.db,deal,version,stage,actor,bot.admins,unrestricted=actor in bot.supervisors)
        return {'version':version}
    if op=='assign':
        deal,target,version=data.get('id'),data.get('operator_id'),data.get('version')
        if type(deal) is not int or type(target) is not int or type(version) is not int or actor not in bot.supervisors:
            raise PermissionError('Assignment not allowed')
        row=visible_deal(bot,deal,actor)
        with bot.db:
            if bot.db.execute('SELECT version FROM deals WHERE id=?',(deal,)).fetchone()[0]!=version: raise ValueError('Stale deal version')
            claim(bot.db,row[0],actor,bot.admins,bot.supervisors,target)
        return {'ok':True}
    raise ValueError('Unknown operation')
