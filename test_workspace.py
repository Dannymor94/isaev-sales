import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from topics import claim

class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4,5},{2,3},forum=True,supervisors={1})
        self.bot.bot_username='SyntheticBot'
        self.msg(1,2,'Книги');self.msg(2,3,'Туры и ретриты')
        with self.db:claim(self.db,2,1,self.bot.admins,self.bot.supervisors,4)
        self.calls.clear()
    def api(self,m,**kw):
        self.calls.append((m,kw))
        if m=='createForumTopic':return {'message_thread_id':100+len(self.calls)}
        return {'message_id':len(self.calls)}
    def msg(self,n,uid,text):
        self.bot.handle({'update_id':n,'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid,'first_name':'Test'},'message_id':n,'text':text}})
    def rpc(self,op,actor=1,**kw):return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def detail(self,uid=2,actor=1,**kw):return self.rpc('client_detail',actor=actor,client_id=uid,**kw)
    def test_exact_client_and_note(self):
        d=self.detail(actor=4)
        self.assertEqual(d['deal_total'],1)
        self.assertEqual([x['client_id'] for x in d['deals']],[2])
        self.assertEqual(self.rpc('client_directory',actor=4)['total'],1)
        version=d['profile_version']
        self.rpc('client_note',actor=4,client_id=2,profile_version=version,note='Synthetic note')
        self.assertTrue(any(x['kind']=='note' and x['detail']=='Synthetic note' for x in self.detail(actor=4)['history']['items']))
        with self.assertRaises(ValueError):self.rpc('client_note',actor=4,client_id=2,profile_version=version,note='duplicate')
        self.assertEqual(self.calls,[])
    def test_permissions_and_transfer(self):
        with self.assertRaises(PermissionError):self.detail(uid=3,actor=4)
        with self.assertRaises(PermissionError):self.detail(actor=5)
        with self.assertRaises(PermissionError):self.rpc('client_note',actor=5,client_id=2,profile_version=1,note='forbidden')
        with self.db:claim(self.db,2,1,self.bot.admins,self.bot.supervisors,5)
        with self.assertRaises(PermissionError):self.detail(actor=4)
        self.assertEqual(self.detail(actor=5)['client_id'],2)
        self.bot.testers.remove(2)
        with self.assertRaises(PermissionError):self.detail()
    def test_deal_history_scope_and_pages(self):
        d=self.detail()['deals'][0]
        self.rpc('stage',id=d['id'],version=d['version'],stage='won')
        with self.db:claim(self.db,2,1,self.bot.admins,self.bot.supervisors,5)
        self.assertEqual(self.detail(actor=5)['deal_total'],0)
        self.assertFalse(any(x['deal_id']==d['id'] for x in self.detail(actor=5)['history']['items']))
        self.assertEqual(self.detail()['deal_total'],1)
        for i in range(35):
            self.rpc('client_note',client_id=2,profile_version=self.detail()['profile_version'],note='Note '+str(i))
        a=self.detail()['history'];b=self.detail(history_offset=30)['history']
        self.assertTrue(a['has_more'])
        self.assertEqual(len(a['items']),30)
        self.assertFalse(set((x['kind'],x['id']) for x in a['items']) & set((x['kind'],x['id']) for x in b['items']))
        self.assertEqual(self.detail(deal_offset=40)['deals'],[])
        self.assertEqual(self.detail(deal_offset=40)['deal_total'],1)
