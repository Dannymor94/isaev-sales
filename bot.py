import json, os, sqlite3, time, urllib.request, urllib.error, logging
from pathlib import Path

MENU = {'Туры и ретриты':'Расскажите, какое путешествие вас интересует. Ассистент поможет узнать программу и условия.', 'Консультации':'Напишите, что хотели бы узнать о консультациях. Ассистент подскажет формат и доступное время.', 'Книги':'Напишите, какая книга или формат вас интересует. Ассистент поможет с заказом.', 'Йога и медитация':'Напишите, какая практика вас интересует. Ассистент подскажет расписание и условия.', 'Написать ассистенту':'Напишите ваш вопрос в этом чате. Ассистент ответит здесь.'}
KEYBOARD = {'keyboard': [[{'text':x} for x in list(MENU)[i:i+2]] for i in range(0,len(MENU),2)],'resize_keyboard':True}
WELCOME = 'Здравствуйте! Здесь можно узнать о турах, консультациях, книгах и практиках Александра Исаева. Выберите направление или напишите ассистенту.'

def ids(name):
    return {int(i.strip()) for i in os.getenv(name,'').split(',') if i.strip()}

class API:
    def __init__(self, token): self.token=token
    def __call__(self, method, **data):
        url=f'https://api.telegram.org/bot{self.token}/{method}'
        req=urllib.request.Request(url, data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(req,timeout=45) as response: result=json.load(response)
        except urllib.error.HTTPError as e:
            # Never log URL or token. Telegram may return a retry hint.
            result=json.loads(e.read())
        if not result.get('ok'):
            raise RuntimeError(f'Telegram {method}: error {result.get("error_code","unknown")}')
        return result['result']

class Bot:
    def __init__(self, api, db, admin_chat, admins, testers):
        self.api,self.db,self.admin_chat,self.admins,self.testers=api,db,admin_chat,admins,testers
        db.executescript('''CREATE TABLE IF NOT EXISTS clients(id INTEGER PRIMARY KEY, source TEXT NOT NULL DEFAULT '', interest TEXT NOT NULL DEFAULT '');
        CREATE TABLE IF NOT EXISTS routes(message_id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS updates(id INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS events(update_id INTEGER PRIMARY KEY, client_id INTEGER NOT NULL, direction TEXT NOT NULL, operator_id INTEGER, kind TEXT NOT NULL);
        ''')
    def send(self, chat, text, **kw): return self.api('sendMessage',chat_id=chat,text=text,**kw)
    def route(self, mid, uid): self.db.execute('INSERT OR REPLACE INTO routes VALUES (?,?)',(mid,uid))
    def event(self, update, uid, direction, operator, kind): self.db.execute('INSERT OR IGNORE INTO events VALUES (?,?,?,?,?)',(update,uid,direction,operator,kind))
    def handle(self, update):
        n=update['update_id']
        if self.db.execute('SELECT 1 FROM updates WHERE id=?',(n,)).fetchone(): return
        self.process(update)
        self.db.execute('INSERT INTO updates VALUES (?)',(n,)); self.db.commit()
    def process(self, update):
        msg=update.get('message')
        if not msg: return
        chat=msg['chat']; cid=chat['id']; sender=msg.get('from',{}); uid=sender.get('id'); txt=msg.get('text',''); mid=msg['message_id']; n=update['update_id']
        if not uid or sender.get('is_bot') or msg.get('sender_chat'): return
        cmd=txt.split(maxsplit=1)[0].split('@')[0] if txt else ''
        if cid==self.admin_chat and uid in self.admins:
            if cmd=='/id': self.send(cid,f'ID группы: {cid}\nВаш ID: {uid}'); return
            if txt.startswith('/'): return
            ref=msg.get('reply_to_message',{}).get('message_id')
            target=self.db.execute('SELECT client_id FROM routes WHERE message_id=?',(ref,)).fetchone()
            if not target: return  # Unrelated admin chatter is never forwarded.
            client=target[0]
            if client not in self.testers: return
            try: self.api('copyMessage',chat_id=client,from_chat_id=cid,message_id=mid)
            except RuntimeError:
                self.send(cid,'Ответ не подтверждён Telegram. Проверьте доставку перед повтором.'); return
            self.route(mid,client); self.event(n,client,'out',uid,'reply'); self.send(cid,'Ответ отправлен.'); return
        if chat.get('type')!='private': return
        if cmd=='/id': self.send(cid,f'Ваш Telegram ID: {uid}'); return
        if uid not in self.testers: self.send(cid,'Бот пока работает в закрытом тестовом режиме.'); return
        self.db.execute('INSERT OR IGNORE INTO clients(id) VALUES (?)',(uid,))
        if cmd=='/start':
            source=txt.partition(' ')[2].strip()[:64]
            if source and all(c.isascii() and (c.isalnum() or c in '-_') for c in source):
                self.db.execute("UPDATE clients SET source=? WHERE id=? AND source=''",(source,uid))
            self.send(cid,WELCOME,reply_markup=KEYBOARD); return
        if cmd=='/menu': self.send(cid,'Выберите направление:',reply_markup=KEYBOARD); return
        if txt in MENU:
            self.db.execute('UPDATE clients SET interest=? WHERE id=?',(txt,uid)); self.send(cid,MENU[txt])
        if txt.startswith('/'): return
        label=self.db.execute('SELECT source,interest FROM clients WHERE id=?',(uid,)).fetchone()
        notice=self.send(self.admin_chat,f'Клиент #{uid}\nИсточник: {label[0] or "не указан"}\nИнтерес: {label[1] or "не указан"}\nОтветьте на это сообщение или на сообщение клиента.')
        self.route(notice['message_id'],uid)
        try:
            copied=self.api('copyMessage',chat_id=self.admin_chat,from_chat_id=cid,message_id=mid)
            self.route(copied['message_id'],uid); self.event(n,uid,'in',None,'message')
        except RuntimeError:
            self.send(self.admin_chat,'Не удалось подтвердить копирование сообщения клиента.')
            self.send(cid,'Не удалось передать сообщение. Попробуйте отправить текст.')

def main():
    token=os.environ['BOT_TOKEN']; admins=ids('ADMIN_IDS'); testers=ids('TESTER_IDS'); admin_chat=int(os.environ['ADMIN_CHAT_ID'])
    if not admins or not testers or admin_chat>=0: raise SystemExit('Configure ADMIN_IDS, TESTER_IDS and negative ADMIN_CHAT_ID')
    path=Path(os.getenv('DB_PATH','data/bot.sqlite3')); path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path); api=API(token); bot=Bot(api,db,admin_chat,admins,testers)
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
