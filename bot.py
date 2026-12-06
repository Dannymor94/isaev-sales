import json, os, sqlite3, time, urllib.request, urllib.error, logging, re
from pathlib import Path
from core import DIRECTIONS, migrate, open_deal, remember_route, lookup_route, Delivery, recover_interrupted
from topics import migrate_topics, save_profile, supervisor_ids, claim, sync_deal_owner, topic_client, ensure_topic, refresh_card
from first_touch import migrate_invites, redeem, PREFIX
from prospects import migrate_prospects
from workspace import migrate_workspace
from commerce import migrate_templates
from sales import migrate_corrections
from stable import migrate_stable, remember_context, expect_reply, link_reply, answered, outbound_unresolved, contact_blocked, set_contact

MENU = {'Туры и ретриты':'Расскажите, какое путешествие вас интересует. Ассистент поможет узнать программу и условия.', 'Консультации':'Напишите, что хотели бы узнать о консультациях. Ассистент подскажет формат и доступное время.', 'Книги':'Напишите, какая книга или формат вас интересует. Ассистент поможет с заказом.', 'Йога и медитация':'Напишите, какая практика вас интересует. Ассистент подскажет расписание и условия.', 'Написать ассистенту':'Напишите ваш вопрос в этом чате. Ассистент ответит здесь.'}
KEYBOARD = {'keyboard': [[{'text':x} for x in list(MENU)[i:i+2]] for i in range(0,len(MENU),2)],'resize_keyboard':True}
WELCOME = 'Здравствуйте! Здесь можно узнать о турах, консультациях, книгах и практиках Александра Исаева. Выберите направление или напишите ассистенту.'

def ids(name):
    return {int(i.strip()) for i in os.getenv(name,'').split(',') if i.strip()}

class API:
    def __init__(self, token): self.token=token
    def __call__(self, method, **data):
        timeout=data.pop('_timeout',None)
        url=f'https://api.telegram.org/bot{self.token}/{method}'
        req=urllib.request.Request(url, data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=timeout if timeout is not None else (8 if method in ('editMessageText','setChatMenuButton','pinChatMessage') else 45)) as response: result=json.load(response)
        except urllib.error.HTTPError as e:
            # Never log URL or token. Telegram may return a retry hint.
            result=json.loads(e.read())
        if not result.get('ok'):
            if method=='editMessageText' and result.get('error_code')==400 and str(result.get('description','')).startswith('Bad Request: message is not modified'):
                return True
            raise RuntimeError(f'Telegram {method}: error {result.get("error_code","unknown")}')
        return result['result']

class Bot:
    def __init__(self, api, db, admin_chat, admins, testers, *, forum=False, supervisors=None):
        self.api,self.db,self.admin_chat,self.admins,self.testers=api,db,admin_chat,admins,testers
        db.executescript('''CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, source TEXT NOT NULL DEFAULT '', interest TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS routes(message_id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS updates(id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS events(update_id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL, direction TEXT NOT NULL, operator_id INTEGER, kind TEXT NOT NULL);
        ''')
        migrate(db)
        migrate_topics(db)
        migrate_invites(db)
        migrate_stable(db)
        migrate_prospects(db)
        migrate_workspace(db)
        migrate_templates(db)
        migrate_corrections(db)
        from scenario_store import migrate_scenarios
        migrate_scenarios(db)
        self.scenarios_enabled=False
        recover_interrupted(db)
        self.forum=forum
        self.supervisors=supervisor_ids(admins,supervisors)
    def send(self, chat, text, **kw): return self.delivery.send('sendMessage',chat_id=chat,text=text,**kw)
    def route(self, mid, uid, thread=0): remember_route(self.db,self.admin_chat,thread,mid,uid)
    def event(self, update, uid, direction, operator, kind): self.db.execute('INSERT OR IGNORE INTO events VALUES (?,?,?,?,?)',(update,uid,direction,operator,kind))
    def handle(self, update):
        n=update['update_id']
        if self.db.execute('SELECT 1 FROM updates WHERE id=?',(n,)).fetchone(): return
        claim=self.db.execute("INSERT OR IGNORE INTO inbox(update_id,state) VALUES (?,'processing')",(n,))
        self.db.commit()
        if not claim.rowcount: return
        self.delivery=Delivery(self.db,self.api,n)
        try:
            self.process(update)
            self.db.execute('INSERT OR IGNORE INTO updates VALUES (?)',(n,))
            self.db.execute("UPDATE inbox SET state='done' WHERE update_id=?",(n,))
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            self.db.execute("UPDATE inbox SET state='unknown' WHERE update_id=?",(n,))
            self.db.commit()
            logging.warning('Update requires reconciliation (%s)',type(exc).__name__)
        finally:
            self.delivery=None
    def process(self, update):
        msg=update.get('message')
        if not msg: return
        chat=msg['chat']; cid=chat['id']; sender=msg.get('from',{}); uid=sender.get('id'); txt=msg.get('text',''); mid=msg['message_id']; n=update['update_id']
        if not uid or sender.get('is_bot') or msg.get('sender_chat'): return
        cmd=txt.split(maxsplit=1)[0].split('@')[0] if txt else ''
        if cid==self.admin_chat and uid in self.admins:
            if cmd=='/id': self.send(cid,f'ID группы: {cid}\nВаш ID: {uid}'); return
            thread=msg.get('message_thread_id') or 0
            if (self.forum and thread<=1) or (not self.forum and thread!=0): return
            target=topic_client(self.db,cid,thread) if self.forum else None
            if self.forum and target not in self.testers: return
            reply_args={'message_thread_id':thread} if thread else {}
            if self.forum and cmd in ('/claim','/assign'):
                try:
                    parts=txt.split()
                    if cmd=='/assign' and len(parts)!=2: raise ValueError('Missing operator')
                    assignee=int(parts[1]) if cmd=='/assign' else uid
                    with self.db: claim(self.db,target,uid,self.admins,self.supervisors,assignee)
                except (PermissionError,ValueError):
                    self.send(cid,'Назначение не разрешено.',**reply_args); return
                refresh_card(self,target)
                self.send(cid,'Ответственный назначен.',**reply_args); return
            if self.forum and cmd=='/card':
                owner=self.db.execute('SELECT owner_id FROM profiles WHERE client_id=?',(target,)).fetchone()
                if uid in self.supervisors or (owner and owner[0]==uid):
                    self.send(cid,'Карточка актуальна.' if refresh_card(self,target) else 'Не удалось подтвердить обновление карточки.',**reply_args)
                return
            if self.forum and cmd=='/send':
                body=txt.partition(' ')[2].strip()
                if not body or len(body)>4000:
                    self.send(cid,'Используйте /send текст сообщения (до 4000 символов).',**reply_args);return
                owner=self.db.execute('SELECT owner_id FROM profiles WHERE client_id=?',(target,)).fetchone()
                if not owner or (owner[0] not in (None,uid) and uid not in self.supervisors):
                    self.send(cid,'Диалог закреплён за другим сотрудником.',**reply_args);return
                if contact_blocked(self.db,target):
                    self.send(cid,'Клиент отказался от контакта. Отправка запрещена.',**reply_args);return
                if outbound_unresolved(self,target):
                    self.send(cid,'Предыдущая отправка требует проверки руководителем. Не повторяйте сообщение.',**reply_args);return
                if getattr(self,'audience_offline_enabled',False) is True:
                    from audience_policy import initiative_allowed
                    if not initiative_allowed(self):
                        self.send(cid,'В пилоте инициативная отправка отключена. Ответьте на текущее входящее сообщение клиента.',**reply_args);return
                if owner[0] is None:
                    with self.db:claim(self.db,target,uid,self.admins,self.supervisors)
                remember_context(self.db,n,target,cid,mid,'out')
                self.delivery.send('sendMessage',chat_id=target,text=body)
                self.event(n,target,'out',uid,'initiative')
                self.send(cid,'Сообщение отправлено. Если это ответ на вопрос клиента, отметьте ожидание в CRM.',**reply_args)
                refresh_card(self,target)
                return
            if txt.startswith('/'): return
            ref=msg.get('reply_to_message',{}).get('message_id')
            replied=msg.get('reply_to_message',{})
            if (replied.get('message_thread_id') or 0)!=thread: return
            client=lookup_route(self.db,cid,thread,ref)
            if client is None or client not in self.testers or (self.forum and client!=target): return
            owner=self.db.execute('SELECT owner_id FROM profiles WHERE client_id=?',(client,)).fetchone()
            if owner is None: return
            if owner[0] not in (None,uid) and uid not in self.supervisors:
                self.send(cid,'Диалог закреплён за другим сотрудником.',**reply_args); return
            if contact_blocked(self.db,client):
                self.send(cid,'Клиент отказался от контакта. Отправка запрещена.',**reply_args);return
            if outbound_unresolved(self,client):
                self.send(cid,'Предыдущая отправка требует проверки руководителем. Не повторяйте сообщение.',**reply_args);return
            if getattr(self,'audience_offline_enabled',False) is True:
                from audience_policy import service_reply_allowed
                if not service_reply_allowed(self,client,cid,thread,ref):
                    self.send(cid,'В пилоте доступен только ответ на текущее входящее сообщение клиента.',**reply_args);return
            if owner[0] is None:
                with self.db: claim(self.db,client,uid,self.admins,self.supervisors)
            remember_context(self.db,n,client,cid,mid,'out')
            self.delivery.send('copyMessage',chat_id=client,from_chat_id=cid,message_id=mid)
            answered(self.db,client,cid,thread,ref)
            self.db.commit()
            self.event(n,client,'out',uid,'reply'); self.send(cid,'Ответ отправлен.',**reply_args)
            if self.forum: refresh_card(self,client)
            return
        if chat.get('type')!='private' or cid!=uid: return
        if cmd=='/id': self.send(cid,f'Ваш Telegram ID: {uid}'); return
        start_arg=txt.partition(' ')[2].strip() if cmd=='/start' else ''
        if start_arg.startswith('crm_d_'):
            if uid not in self.admins:return
            match=re.fullmatch(r'crm_d_([1-9][0-9]{0,15})',start_arg)
            if not match or not getattr(self,'crm_url',None):return
            deal=int(match.group(1))
            from crm import visible_deal
            try:visible_deal(self,deal,uid)
            except PermissionError:
                self.send(cid,'Сделка недоступна.');return
            sep='&' if '?' in self.crm_url else '?'
            self.send(cid,'Открыть сделку:',reply_markup={'inline_keyboard':[[{'text':'Открыть сделку','web_app':{'url':self.crm_url+sep+'deal='+str(deal)}}]]})
            return
        if cmd=='/crm' and uid in self.admins:
            if getattr(self,'crm_url',None):
                self.send(cid,'Открыть реестр сделок:',reply_markup={'inline_keyboard':[[{'text':'Продажи','web_app':{'url':self.crm_url}}]]})
                try:
                    self.api('setChatMenuButton',chat_id=uid,menu_button={'type':'web_app','text':'Продажи','web_app':{'url':self.crm_url}})
                except Exception as exc:
                    logging.warning('CRM menu button not confirmed (%s)',type(exc).__name__)
            else:
                self.send(cid,'CRM пока не включена.')
            return
        if uid not in self.testers: self.send(cid,'Бот пока работает в закрытом тестовом режиме.'); return
        self.db.execute('INSERT OR IGNORE INTO clients(id) VALUES (?)',(uid,))
        save_profile(self.db,uid,sender)
        if cmd in ('/stop','/resume'):
            blocked=cmd=='/stop'
            with self.db:set_contact(self.db,uid,uid,blocked,'client_command')
            self.send(cid,'Хорошо, больше не будем писать. Возобновить общение можно командой /resume.' if blocked else 'Общение возобновлено. Напишите, пожалуйста, чем можем помочь.',**({} if blocked else {'reply_markup':KEYBOARD}))
            if self.forum:refresh_card(self,uid)
            return
        if contact_blocked(self.db,uid):
            if cmd in ('/start','/menu'):
                self.send(cid,'Вы отказались от дальнейших контактов. Если хотите снова общаться с ассистентом, отправьте /resume.')
            return
        if cmd=='/start':
            source=txt.partition(' ')[2].strip()[:64]
            if source.startswith(PREFIX):
                redeem(self,uid,source)
            elif source and all(c.isascii() and (c.isalnum() or c in '-_') for c in source):
                self.db.execute("UPDATE clients SET source=? WHERE id=? AND source=''",(source,uid))
            self.send(cid,WELCOME,reply_markup=KEYBOARD); return
        if cmd=='/menu': self.send(cid,'Выберите направление:',reply_markup=KEYBOARD); return
        if txt.startswith('/'): return
        remember_context(self.db,n,uid,cid,mid,'in')
        new_interest=False
        if txt in MENU:
            if txt in DIRECTIONS:
                new_interest=not self.db.execute("SELECT 1 FROM deals WHERE client_id=? AND direction=? AND product_key='' AND stage NOT IN ('won','lost')",(uid,DIRECTIONS[txt])).fetchone()
                deal=open_deal(self.db,uid,DIRECTIONS[txt])
                sync_deal_owner(self.db,deal,uid)
                self.db.execute('UPDATE clients SET interest=? WHERE id=?',(txt,uid))
        # Repeated contact after all prior deals closed creates a new enquiry.
        if not self.db.execute("SELECT 1 FROM deals WHERE client_id=? AND stage NOT IN ('won','lost') LIMIT 1",(uid,)).fetchone():
            deal=open_deal(self.db,uid,'general')
            sync_deal_owner(self.db,deal,uid)
        needs_reply=txt not in MENU or new_interest or txt=='Написать ассистенту'
        if needs_reply: expect_reply(self.db,uid,n,self.admin_chat)
        self.db.commit()
        if txt in MENU:self.send(cid,MENU[txt])
        if self.forum:
            thread=ensure_topic(self,uid)
            if txt in MENU:
                if new_interest or txt=='Написать ассистенту':
                    note=self.send(self.admin_chat,('Интерес: '+txt) if new_interest else 'Клиент хочет пообщаться с ассистентом.',message_thread_id=thread)
                    self.route(note['message_id'],uid,thread)
                    link_reply(self.db,uid,n,thread,note['message_id'])
                self.event(n,uid,'in',None,'menu')
                self.db.commit();refresh_card(self,uid)
                return
            copied=self.delivery.send('copyMessage',chat_id=self.admin_chat,from_chat_id=cid,message_id=mid,message_thread_id=thread)
            self.route(copied['message_id'],uid,thread); link_reply(self.db,uid,n,thread,copied['message_id']); self.event(n,uid,'in',None,'message')
            self.db.commit();refresh_card(self,uid)
            return
        label=self.db.execute('SELECT source,interest FROM clients WHERE id=?',(uid,)).fetchone()
        name=self.db.execute('SELECT display_name FROM profiles WHERE client_id=?',(uid,)).fetchone()[0]
        notice=self.send(self.admin_chat,f'{name} · #{uid}\n{label[1] or "Общее обращение"}'+(f' · {label[0]}' if label[0] else '')+'\nОтветьте через Reply.')
        self.route(notice['message_id'],uid)
        copied=self.delivery.send('copyMessage',chat_id=self.admin_chat,from_chat_id=cid,message_id=mid)
        self.route(copied['message_id'],uid); link_reply(self.db,uid,n,0,copied['message_id']); self.event(n,uid,'in',None,'message')

def main():
    token=os.environ['BOT_TOKEN']; admins=ids('ADMIN_IDS'); testers=ids('TESTER_IDS'); admin_chat=int(os.environ['ADMIN_CHAT_ID'])
    if not admins or not testers or admin_chat>=0: raise SystemExit('Configure ADMIN_IDS, TESTER_IDS and negative ADMIN_CHAT_ID')
    path=Path(os.getenv('DB_PATH','data/bot.sqlite3')); path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path); api=API(token); bot=Bot(api,db,admin_chat,admins,testers,forum=os.getenv('FORUM_MODE')=='1',supervisors=ids('SUPERVISOR_IDS') if 'SUPERVISOR_IDS' in os.environ else None)
    if bot.forum and not api('getChat',chat_id=admin_chat).get('is_forum'): raise SystemExit('FORUM_MODE requires a forum supergroup')
    api('getMe')
    if api('getWebhookInfo').get('url'): raise SystemExit('Webhook already configured; refusing to replace it')
    offset=db.execute('SELECT COALESCE(MAX(id)+1,0) FROM updates').fetchone()[0]
    while True:
        try:
            for update in api('getUpdates',offset=offset,timeout=30,allowed_updates=['message']):
                bot.handle(update); offset=update['update_id']+1
        except Exception as e:
            db.rollback(); logging.warning('Polling failed (%s); retry in 10 sec',type(e).__name__); time.sleep(10)

if __name__=='__main__': main()
