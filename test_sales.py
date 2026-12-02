import sqlite3
import unittest
from datetime import date, timedelta
from bot import Bot
from crm import dispatch
from sales import today
from test_topics_crm import TOKEN, sign


class SalesTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4,5},{2,3},forum=True,supervisors={1})

    def api(self,method,**kw):
        self.calls.append((method,kw))
        return {'message_thread_id':100+len(self.calls)} if method=='createForumTopic' else {'message_id':len(self.calls)}

    def incoming(self,n,uid,text):
        self.bot.handle({'update_id':n,'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid,'first_name':'Test'},'message_id':n,'text':text}})

    def call(self,op,actor=1,**kw):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))

    def deal(self):
        return self.call('list')['deals'][0]

    def set_action(self,d,action,due,actor=1):
        return self.call('next_action',actor=actor,id=d['id'],version=d['version'],action=action,due_date=due)

    def test_due_and_overdue(self):
        self.incoming(1,2,'Книги');a=self.deal()
        self.set_action(a,'Ответить',today())
        self.incoming(2,3,'Туры и ретриты');b=self.deal()
        yesterday=(date.fromisoformat(today())-timedelta(days=1)).isoformat()
        self.set_action(b,'Уточнить',yesterday)
        r=self.call('list',work='due')
        self.assertEqual(r['due_count'],2)
        self.assertEqual(r['total'],2)
        self.assertEqual(len(self.call('list',direction='books',work='due')['deals']),1)

    def test_future_and_closed_excluded(self):
        self.incoming(1,2,'Книги');d=self.deal()
        tomorrow=(date.fromisoformat(today())+timedelta(days=1)).isoformat()
        self.set_action(d,'Позвонить',tomorrow)
        self.assertEqual(self.call('list',work='due')['total'],0)
        self.set_action(self.deal(),'Ответить',today())
        d=self.deal()
        self.call('stage',id=d['id'],version=d['version'],stage='won')
        self.assertEqual(self.call('list',work='due')['total'],0)
        with self.assertRaises(ValueError):self.set_action(self.deal(),'Нельзя',today())

    def test_clear_and_history(self):
        self.incoming(1,2,'Книги')
        d=self.deal();self.set_action(d,'Ответить',today())
        with self.assertRaises(ValueError):self.set_action(d,'Устарело',today())
        fresh=self.deal();self.set_action(fresh,'','')
        self.assertEqual(self.deal()['next_action'],'')
        self.assertEqual(self.db.execute('SELECT action FROM next_action_events ORDER BY id').fetchall(),[('Ответить',),('',)])

    def test_invalid_date_and_access(self):
        self.incoming(1,2,'Книги');d=self.deal()
        for action,due in [('','2026-12-01'),('Да','2026-02-30'),('Да','20261202')]:
            with self.assertRaises(ValueError):self.set_action(d,action,due)
        with self.assertRaises(PermissionError):self.set_action(d,'Чужая задача',today(),actor=5)
        self.assertEqual(self.call('list',actor=5,work='due')['due_count'],0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM next_action_events').fetchone()[0],0)

    def test_classification_preserves_id(self):
        self.incoming(1,2,'Здравствуйте');d=self.deal()
        self.set_action(d,'Отправить программу',today())
        d=self.deal()
        self.call('classify',id=d['id'],version=d['version'],direction='tours')
        new=self.deal()
        self.assertEqual((new['id'],new['direction'],new['next_action']),(d['id'],'tours','Отправить программу'))
        self.assertEqual(self.db.execute('SELECT old_direction,new_direction FROM deal_classification_events').fetchone(),('general','tours'))

    def test_classification_duplicate_rollback(self):
        self.incoming(1,2,'Здравствуйте');general=self.deal()
        self.incoming(2,2,'Книги')
        with self.assertRaises(sqlite3.IntegrityError):
            self.call('classify',id=general['id'],version=general['version'],direction='books')
        self.assertEqual(len(self.call('list')['deals']),2)
        self.assertEqual(self.call('list',direction='general')['deals'][0]['version'],general['version'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM deal_classification_events').fetchone()[0],0)
