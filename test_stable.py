import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from core import change_stage


class StableTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.fail=False
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},forum=True,supervisors={1})

    def api(self,method,**kw):
        self.calls.append((method,kw))
        if self.fail and method=='copyMessage':raise TimeoutError()
        if method=='createForumTopic':return {'message_thread_id':100+len(self.calls)}
        return {'message_id':len(self.calls)}

    def msg(self,n,uid,text,thread=None,reply=None):
        chat=self.bot.admin_chat if uid in self.bot.admins and thread is not None else uid
        m={'chat':{'id':chat,'type':'supergroup' if chat<0 else 'private'},'from':{'id':uid,'first_name':'Test'},'message_id':n,'text':text}
        if thread is not None:m['message_thread_id']=thread
        if reply is not None:m['reply_to_message']={'message_id':reply,'message_thread_id':thread}
        self.bot.handle({'update_id':n,'message':m})

    def call(self,op,actor=1,**kw):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))

    def pending(self,uid):
        return self.db.execute('SELECT thread_id,message_id FROM reply_queue WHERE client_id=?',(uid,)).fetchone()

    def test_latest_reply_only_clears_own_client(self):
        self.msg(1,2,'Hi');thread,old=self.pending(2)
        self.msg(2,2,'Again');_,latest=self.pending(2)
        self.msg(3,3,'Other')
        self.assertEqual(self.call('reply_queue')['total'],2)
        self.assertEqual(self.call('reply_queue',actor=4)['total'],0)
        self.msg(4,4,'Old reply',thread,old)
        self.assertEqual(self.pending(2),(thread,latest))
        self.assertEqual(self.call('reply_queue',actor=4)['total'],1)
        self.msg(5,4,'Reply',thread,latest)
        self.assertIsNone(self.pending(2))
        self.assertIsNotNone(self.pending(3))

    def test_repeated_menu_does_not_create_new_wait(self):
        self.msg(1,2,'Книги');t,m=self.pending(2)
        self.msg(2,1,'Reply',t,m)
        self.msg(3,2,'Книги')
        self.assertIsNone(self.pending(2))

    def test_closed_deal_new_enquiry(self):
        self.msg(1,2,'Книги')
        d=self.call('list')['deals'][0]
        self.call('stage',id=d['id'],version=d['version'],stage='won')
        self.msg(2,2,'New question')
        deals=self.call('list')['deals']
        self.assertEqual({(d['direction'],d['stage']) for d in deals},{('books','won'),('general','new')})

    def test_unknown_visible_and_review_never_replays(self):
        self.fail=True;self.msg(1,2,'Hi')
        self.assertFalse(self.call('reply_queue')['clients'][0]['delivered'])
        self.assertEqual(self.call('incidents')['total'],1)
        with self.assertRaises(PermissionError):self.call('incidents',actor=4)
        before=len(self.calls)
        self.call('incident_review',id=1,note='Проверено вручную')
        self.assertEqual(self.call('incidents')['total'],0)
        self.assertEqual(self.db.execute('SELECT state FROM inbox').fetchone()[0],'unknown')
        self.assertEqual(len(self.calls),before)

    def test_failed_reply_keeps_waiting(self):
        self.msg(1,2,'Hi');t,m=self.pending(2)
        self.fail=True;self.msg(2,1,'Reply',t,m)
        self.assertEqual(self.pending(2),(t,m))
        self.assertEqual(self.call('incidents')['total'],1)

    def test_menu_button_private_admin_only(self):
        self.bot.crm_url='https://example.invalid/crm?v=06'
        self.msg(1,1,'/crm')
        self.assertEqual([k['chat_id'] for m,k in self.calls if m=='setChatMenuButton'],[1])
        self.msg(2,2,'/crm')
        self.assertEqual([k['chat_id'] for m,k in self.calls if m=='setChatMenuButton'],[1])

    def test_manual_review_requires_current_item_and_permission(self):
        self.msg(1,2,'Hi')
        self.msg(2,2,'New message')
        with self.assertRaises(PermissionError):
            self.call('reply_review',actor=4,client_id=2,update_id=2,note='checked')
        with self.assertRaises(ValueError):
            self.call('reply_review',client_id=2,update_id=1,note='checked')
        before=len(self.calls)
        self.call('reply_review',client_id=2,update_id=2,note='Answered elsewhere')
        self.assertIsNone(self.pending(2))
        self.assertEqual(self.db.execute('SELECT note FROM reply_reviews').fetchone()[0],'Answered elsewhere')
        self.assertEqual(len(self.calls),before)

    def test_overdue_scope(self):
        self.msg(1,2,'Hi');d=self.call('list')['deals'][0]
        self.call('next_action',id=d['id'],version=d['version'],action='Call',due_date='2000-01-01')
        self.assertEqual(self.call('list')['overdue_count'],1)
        self.assertEqual(self.call('list',work='overdue')['total'],1)
        self.assertEqual(self.call('list',work='today')['total'],0)
