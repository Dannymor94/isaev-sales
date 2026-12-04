"""Manual commercial accounting for the pilot, not a payment processor."""
import re
from urllib.parse import unquote
from core import DIRECTIONS, open_deal
from sales import active_deal
from topics import sync_deal_owner

MAX_RUB=100_000_000
TEMPLATES=[
    {'name':'Первый ответ','text':'Здравствуйте! Спасибо, что написали. Я помогаю Александру с организацией его мероприятий и с удовольствием подскажу вам подробности. Что для вас сейчас особенно важно узнать?'},
    {'name':'Уточнение интереса','text':'Подскажите, пожалуйста, какой формат вам был бы наиболее удобен? Так я смогу предложить подходящий вариант.'},
    {'name':'Предложение','text':'Подготовил(а) информацию для вас. Если хотите, можем вместе уточнить детали и подобрать подходящий вариант.'},
    {'name':'Повторный контакт','text':'Здравствуйте! Хотел(а) уточнить, остались ли у вас вопросы. Если сейчас неактуально, всё в порядке — напишите, когда будет удобно.'},
    {'name':'Уточнение оплаты','text':'Подскажите, пожалуйста, нужна ли помощь с оформлением или оплатой? Буду на связи.'},
]

def rub(value):
    if type(value) is not int or not 0<=value<=MAX_RUB:
        raise ValueError('Amount must be whole rubles within pilot limit')
    return value

def products(bot, actor):
    if actor not in bot.admins: raise PermissionError('Unauthorized')
    supervisor=actor in bot.supervisors
    return [{'id':r[0],'direction':r[1],'name':r[2],'price_rub':r[3],'active':bool(r[4]),'version':r[5]}
            for r in bot.db.execute('SELECT id,direction,name,price_rub,active,version FROM catalog_products WHERE active=1 OR ? ORDER BY direction,name',(supervisor,))]

def save_product(bot, actor, data):
    if actor not in bot.supervisors: raise PermissionError('Catalog edit denied')
    db=bot.db
    iid,version,direction,name,price,active=(data.get(k) for k in ('id','version','direction','name','price_rub','active'))
    if direction not in DIRECTIONS.values() or not isinstance(name,str) or not name.strip() or len(name)>120 or type(active) is not bool:
        raise ValueError('Invalid catalog product')
    name=name.strip();rub(price)
    if iid is None:
        cur=db.execute('INSERT INTO catalog_products(direction,name,price_rub,active) VALUES (?,?,?,?)',(direction,name,price,int(active)))
        iid=cur.lastrowid
    else:
        if type(iid) is not int or type(version) is not int: raise ValueError('Invalid product version')
        row=db.execute('SELECT direction,version FROM catalog_products WHERE id=?',(iid,)).fetchone()
        if not row or row!=(direction,version): raise ValueError('Stale product or immutable direction')
        cur=db.execute('UPDATE catalog_products SET name=?,price_rub=?,active=?,version=version+1 WHERE id=? AND version=?',(name,price,int(active),iid,version))
        if cur.rowcount!=1: raise ValueError('Stale product')
    db.execute('INSERT INTO catalog_events(product_id,actor_id,name,price_rub,active) VALUES (?,?,?,?,?)',(iid,actor,name,price,int(active)))
    return iid

def product_for(db, product, direction):
    if type(product) is not int: raise ValueError('Invalid product')
    row=db.execute('SELECT name,price_rub FROM catalog_products WHERE id=? AND direction=? AND active=1',(product,direction)).fetchone()
    if not row: raise ValueError('Product unavailable or wrong direction')
    return row

def balance(db, deal):
    return db.execute('SELECT COALESCE(SUM(amount_rub),0) FROM payment_entries WHERE deal_id=?',(deal,)).fetchone()[0]

def quote(db, deal, version, actor, product, price):
    rub(price)
    row=active_deal(db,deal,version)
    key='' if product is None else str(product)
    old=db.execute('SELECT product_key FROM deals WHERE id=?',(deal,)).fetchone()[0]
    existing=db.execute('SELECT product_name,price_rub FROM deal_terms WHERE deal_id=?',(deal,)).fetchone()
    if key==old and existing and key:
        name=existing[0] # preserve original product snapshot, including retired product
    elif product is None: name=''
    else: name,_=product_for(db,product,row[2])
    if key!=old and db.execute('SELECT 1 FROM payment_entries WHERE deal_id=?',(deal,)).fetchone():
        raise ValueError('Cannot change product with payment history')
    if price<balance(db,deal): raise ValueError('Price below recorded payments')
    if old==key and existing==(name,price): return version
    cur=db.execute('UPDATE deals SET product_key=?,version=version+1 WHERE id=? AND version=?',(key,deal,version))
    if cur.rowcount!=1: raise ValueError('Stale deal')
    db.execute("""INSERT INTO deal_terms VALUES (?,?,?) ON CONFLICT(deal_id)
               DO UPDATE SET product_name=excluded.product_name,price_rub=excluded.price_rub""",(deal,name,price))
    db.execute('INSERT INTO deal_term_events(deal_id,actor_id,product_key,product_name,price_rub) VALUES (?,?,?,?,?)',(deal,actor,key,name,price))
    return version+1

def add_payment(bot, deal, version, actor, amount, note):
    db=bot.db
    if type(amount) is not int or amount==0 or abs(amount)>MAX_RUB or not isinstance(note,str) or not note.strip() or len(note)>240:
        raise ValueError('Invalid manual payment')
    row=db.execute('SELECT version,stage FROM deals WHERE id=?',(deal,)).fetchone()
    if not row or row[0]!=version: raise ValueError('Stale deal')
    if amount<0 and actor not in bot.supervisors: raise PermissionError('Refund requires supervisor')
    if amount>0 and row[1]=='lost': raise ValueError('Cannot record payment on lost deal')
    terms=db.execute('SELECT price_rub FROM deal_terms WHERE deal_id=?',(deal,)).fetchone()
    if not terms or not 0<=balance(db,deal)+amount<=terms[0]:
        raise ValueError('Payment outside agreed amount')
    cur=db.execute('UPDATE deals SET version=version+1 WHERE id=? AND version=?',(deal,version))
    if cur.rowcount!=1: raise ValueError('Stale deal')
    db.execute('INSERT INTO payment_entries(deal_id,actor_id,amount_rub,note) VALUES (?,?,?,?)',(deal,actor,amount,note.strip()))
    return version+1

def create_deal(bot, actor, client, direction, product):
    db=bot.db
    if type(client) is not int or client not in bot.testers or direction not in DIRECTIONS.values():
        raise ValueError('Invalid client or direction')
    profile=db.execute('SELECT owner_id FROM profiles WHERE client_id=?',(client,)).fetchone()
    if not profile or (actor not in bot.supervisors and profile[0]!=actor):
        raise PermissionError('Client not accessible')
    key='' if product is None else str(product)
    name,price=('',None) if product is None else product_for(db,product,direction)
    old=db.execute("SELECT id FROM deals WHERE client_id=? AND direction=? AND product_key=? AND stage NOT IN ('won','lost')",(client,direction,key)).fetchone()
    if old:return old[0]
    deal=open_deal(db,client,direction,key,origin='operator')
    sync_deal_owner(db,deal,client)
    if price is not None:
        db.execute('INSERT INTO deal_terms VALUES (?,?,?)',(deal,name,price))
        db.execute('INSERT INTO deal_term_events(deal_id,actor_id,product_key,product_name,price_rub) VALUES (?,?,?,?,?)',(deal,actor,key,name,price))
    return deal


def migrate_templates(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS reply_templates(
      id INTEGER PRIMARY KEY,name TEXT NOT NULL UNIQUE,text TEXT NOT NULL,
      active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),version INTEGER NOT NULL DEFAULT 0);
    CREATE TABLE IF NOT EXISTS template_events(
      id INTEGER PRIMARY KEY,template_id INTEGER NOT NULL REFERENCES reply_templates(id),
      actor_id INTEGER NOT NULL,name TEXT NOT NULL,text TEXT NOT NULL,active INTEGER NOT NULL,
      created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
    """)
    with db:
        if not db.execute("SELECT 1 FROM core_meta WHERE key='reply_templates_v1'").fetchone():
            db.executemany('INSERT INTO reply_templates(name,text) VALUES (?,?)',[(t['name'],t['text']) for t in TEMPLATES])
            db.execute("INSERT INTO core_meta VALUES ('reply_templates_v1','done')")


def templates(bot,actor,include_archived=False):
    if actor not in bot.admins or (include_archived and actor not in bot.supervisors):
        raise PermissionError('Template access denied')
    return [dict(id=i,name=n,text=t,active=bool(a),version=v) for i,n,t,a,v in bot.db.execute(
        'SELECT id,name,text,active,version FROM reply_templates WHERE active=1 OR ? ORDER BY id',(include_archived,))]


def save_template(bot,actor,data):
    if actor not in bot.admins or actor not in bot.supervisors:
        raise PermissionError('Supervisor required')
    iid,version,name,body,active=(data.get(k) for k in ('id','version','name','text','active'))
    if not isinstance(name,str) or not name.strip() or len(name)>100 or not isinstance(body,str) or not body.strip() or len(body)>3000 or type(active) is not bool:
        raise ValueError('Invalid template')
    name,body=name.strip(),body.strip()
    # Never distribute identity-bound invitation codes via shared templates.
    if re.search(r'i_[A-Za-z0-9_-]{24}',unquote(name+'\n'+body)):
        raise ValueError('Personal invitation code is not allowed in shared templates')
    db=bot.db
    with db:
        if iid is None:
            if not active:raise ValueError('New template must be active')
            if db.execute('SELECT COUNT(*) FROM reply_templates').fetchone()[0]>=200:raise ValueError('Template limit')
            iid=db.execute('INSERT INTO reply_templates(name,text,active) VALUES (?,?,?)',(name,body,int(active))).lastrowid
            version=0
        else:
            if type(iid) is not int or type(version) is not int:raise ValueError('Invalid template version')
            row=db.execute('SELECT name,text,active,version FROM reply_templates WHERE id=?',(iid,)).fetchone()
            if not row or row[3]!=version:raise ValueError('Stale template')
            if row[:3]==(name,body,int(active)):return {'id':iid,'version':version}
            cur=db.execute('UPDATE reply_templates SET name=?,text=?,active=?,version=version+1 WHERE id=? AND version=?',(name,body,int(active),iid,version))
            if cur.rowcount!=1:raise ValueError('Stale template')
            version+=1
        db.execute('INSERT INTO template_events(template_id,actor_id,name,text,active) VALUES (?,?,?,?,?)',(iid,actor,name,body,int(active)))
    return {'id':iid,'version':version}


# Manual drafts only. Dates, availability, room allocation and payment details
# require a current administrator confirmation; never inferred from old content.
KIZINKA_PLAYBOOK=(
    ('first','Знакомство','Только при наличии основания и согласия на контакт.',
     'Здравствуйте! Я помогаю Александру Исаеву с организацией его ретритов. Подскажите, пожалуйста, интересно ли Вам узнать о ближайшем ретрите в Кизинке?'),
    ('interest','Есть интерес','Уточнить, что важно человеку; предложить актуальную программу.',
     'Рад, что Вам интересно! Подскажите, пожалуйста, что для Вас особенно важно в этой поездке? Могу поделиться программой и рассказать об условиях участия.'),
    ('site','Программа и сайт','Вставить проверенную актуальную ссылку на сайт перед отправкой.',
     'Здесь собрана информация о ретрите в Кизинке: [актуальная ссылка на сайт]. Посмотрите, пожалуйста, в удобное для Вас время. Если появятся вопросы по программе или размещению, буду на связи.'),
    ('bot','Приглашение в бот','Использовать персональную ссылку из раздела первых касаний; не отправлять при отказе.',
     'Приглашаю Вас в нашего Telegram-бота. Там Вы сможете продолжить общение со мной и задать вопросы о ретрите: [персональная ссылка из CRM].'),
    ('details','Вопрос об условиях','Проверить цену, наличие мест и вариант размещения у администратора; не обещать бронь.',
     'Подскажите, пожалуйста, какой вариант размещения Вам был бы удобен? Уточню актуальные условия и наличие мест, чтобы Вы могли спокойно определиться.'),
    ('later','Нужно время','Согласовать срок повторного контакта; без согласия не планировать повторное сообщение.',
     'Конечно, не торопитесь. Подскажите, пожалуйста, будет ли Вам удобно, если я свяжусь с Вами позже, или лучше оставить инициативу за Вами?'),
    ('book','Готовность к участию','Проверить наличие мест и согласовать условия с администратором; оплата только после фактического подтверждения.',
     'Хорошо! Уточню наличие подходящего места и расскажу, как оформить участие. До подтверждения администратором бронь не считается оформленной.'),
    ('decline','Отказ','Если человек отказался от контакта, зафиксировать отказ и прекратить сообщения. Этот текст — только ответ на текущий отказ, до установки запрета.',
     'Спасибо, что ответили. Больше не буду Вас беспокоить. Всего доброго!'),
)


def kizinka_playbook(bot,actor):
    if actor not in bot.admins:raise PermissionError('Operator required')
    return {'items':[dict(key=k,name='Кизинка · '+n,guide=g,text=t) for k,n,g,t in KIZINKA_PLAYBOOK]}
