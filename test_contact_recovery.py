import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from stable import contact_blocked

class ContactRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},forum=True,supervisors={1})
        self.bot.bot_username='SyntheticBot'
    def api(self,m,**kw):
        self.calls.append((m,kw))
        if m=='createForumTopic':return {'message_thread_id':100+len(self.calls)}
        return {'message_id':len(self.calls)}
    def msg(self,n,uid,text,t=None,reply=None):
        chat=self.bot.admin_chat if t else uid
        m={'chat':{'id':chat,'type':'supergroup' if t else 'private'},'from':{'id':uid,'first_name':'Test'},'message_id':n,'text':text}
        if t:m['message_thread_id']=t
        if reply:m['reply_to_message']={'message_id':reply,'message_thread_id':t}
        self.bot.handle({'update_id':n,'message':m})
    def rpc(self,op,actor=1,**kw):return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def test_refusal_cancels_drafts_and_blocks_both_sends(self):
        self.msg(1,2,'Hi')
        d=self.rpc('list')['deals'][0]
        self.rpc('followup_save',id=d['id'],version=d['version'],text='Later',due_at='2000-01-01T10:00')
        t,m=self.db.execute('SELECT thread_id,message_id FROM reply_queue').fetchone()
        self.msg(2,2,'/stop')
        self.assertTrue(contact_blocked(self.db,2))
        self.assertEqual(self.rpc('reply_queue')['total'],0)
        self.assertEqual(self.db.execute('SELECT COUNT(*) FROM followup_drafts').fetchone()[0],0)
        self.calls.clear()
        self.msg(3,1,'/send hello',t)
        self.msg(4,1,'reply',t,m)
        self.assertFalse(any(k['chat_id']==2 for _,k in self.calls))
        self.msg(5,2,'/start')
        self.assertTrue(contact_blocked(self.db,2))
        self.msg(6,2,'/resume')
        self.assertFalse(contact_blocked(self.db,2))
        self.assertEqual(self.rpc('reply_queue')['total'],0)
        self.msg(7,1,'/send hello',t)
        self.assertTrue(any(k['chat_id']==2 and k.get('text')=='hello' for _,k in self.calls))
    def test_operator_refusal_permissions(self):
        self.msg(1,2,'Hi')
        d=self.rpc('list')['deals'][0]
        with self.assertRaises(PermissionError):self.rpc('contact_stop',actor=4,client_id=2,profile_version=d['profile_version'])
        self.rpc('contact_stop',client_id=2,profile_version=d['profile_version'])
        self.assertTrue(self.rpc('list')['deals'][0]['contact_blocked'])
        with self.assertRaises(PermissionError):self.rpc('invite_prepare',target_id=2,source='test',direction='tours',permission=True)
    def test_recover_confirmed_create_only(self):
        self.msg(1,2,'Hi')
        t=self.db.execute('SELECT thread_id FROM client_topics').fetchone()[0]
        with self.db:
            self.db.execute('DELETE FROM topic_cards')
            self.db.execute('DELETE FROM scoped_routes')
            self.db.execute("DELETE FROM outbox WHERE method!='createForumTopic'")
            self.db.execute("UPDATE client_topics SET state='unknown',thread_id=NULL,card_state='pending'")
        self.calls.clear()
        with self.assertRaises(PermissionError):self.rpc('topic_recover',actor=4,client_id=2)
        self.assertEqual(self.rpc('topic_recover',client_id=2)['thread_id'],t)
        self.assertEqual(self.calls,[])
        with self.assertRaises(ValueError):self.rpc('topic_recover',client_id=2)
        self.msg(2,2,'Again')
        self.assertFalse(any(m=='createForumTopic' for m,k in self.calls))
    def test_unconfirmed_create_never_rebound(self):
        self.msg(1,2,'Hi')
        with self.db:
            self.db.execute("UPDATE client_topics SET state='unknown',thread_id=NULL,card_state='pending'")
            self.db.execute("UPDATE outbox SET state='unknown',result_id=NULL WHERE method='createForumTopic'")
        with self.assertRaises(ValueError):self.rpc('topic_recover',client_id=2)

    def test_card_recovery_and_diagnostics(self):
        self.msg(1,2,'Hi')
        mid=self.db.execute('SELECT message_id FROM topic_cards').fetchone()[0]
        with self.db:
            self.db.execute('DELETE FROM topic_cards')
            self.db.execute("UPDATE client_topics SET card_state='unknown'")
        self.calls.clear()
        with self.assertRaises(PermissionError):self.rpc('diagnostics',actor=4)
        self.assertEqual(self.rpc('diagnostics')['unknown_cards'],1)
        self.assertEqual(self.rpc('card_recover',client_id=2)['message_id'],mid)
        self.assertEqual(self.calls,[])
        self.assertEqual(self.rpc('diagnostics')['card_recoveries'],1)
        with self.assertRaises(ValueError):self.rpc('card_recover',client_id=2)
    def test_refusal_terminates_prepared_invitation(self):
        self.rpc('invite_prepare',target_id=2,source='test',direction='tours',permission=True)
        self.msg(1,2,'/stop')
        self.msg(2,2,'/resume')
        inv=self.rpc('invitations')['invitations'][0]
        self.assertEqual(inv['state'],'declined')
        self.assertIsNone(inv['url'])

    def test_refusal_cancels_tasks_and_prevents_revival(self):
        self.msg(1,2,'Hi')
        d=self.rpc('list')['deals'][0]
        self.rpc('next_action',id=d['id'],version=d['version'],action='Old contact',due_date='2000-01-01')
        self.msg(2,2,'/stop')
        d=self.rpc('list')['deals'][0]
        self.assertEqual(d['next_action'],'')
        with self.assertRaises(PermissionError):self.rpc('next_action',id=d['id'],version=d['version'],action='New contact',due_date='2000-01-01')
        self.msg(3,2,'/resume')
        self.assertEqual(self.rpc('list')['due_count'],0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM next_action_events WHERE action=''").fetchone()[0],1)
    def test_legacy_unattributed_outbound_quarantine(self):
        self.msg(1,2,'Hi')
        t,m=self.db.execute('SELECT thread_id,message_id FROM reply_queue').fetchone()
        with self.db:
            self.db.execute("INSERT INTO inbox(update_id,state) VALUES (99,'unknown')")
            self.db.execute("INSERT INTO outbox VALUES (99,1,'copyMessage',2,'unknown',NULL)")
        self.calls.clear()
        self.msg(2,1,'/send hello',t)
        self.msg(3,1,'reply',t,m)
        self.assertFalse(any(k['chat_id']==2 for _,k in self.calls))
        self.rpc('incident_review',id=99,note='Synthetic manual reconciliation')
        self.msg(4,1,'/send hello',t)
        self.assertTrue(any(k['chat_id']==2 for _,k in self.calls))
