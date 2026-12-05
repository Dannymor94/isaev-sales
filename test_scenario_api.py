import sqlite3
import unittest
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from stable import contact_blocked

class ScenarioAPITests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2},supervisors={1})
        self.bot.handle({'update_id':1,'message':{'chat':{'id':2,'type':'private'},'from':{'id':2,'first_name':'Test'},'message_id':1,'text':'Туры и ретриты'}})
        self.d=self.rpc('list')['deals'][0]
        self.calls.clear()
    def api(self,m,**kw):
        self.calls.append((m,kw));return {'message_id':len(self.calls)}
    def rpc(self,op,actor=1,**kw):return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def enable(self):
        self.bot.scenarios_enabled=True
        self.rpc('scenario_seed')
        self.rpc('prospect_create',target_id=2,name='Synthetic',source='Test',direction='tours')
        self.rpc('prospect_event',target_id=2,version=0,kind='permission_granted',note='Synthetic evidence')
        s=self.rpc('scenario_status',id=self.d['id'])
        self.rpc('scenario_attach',id=self.d['id'],version=s['deal_version'],graph_digest=s['latest']['digest'])
    def test_flag_and_seed_permissions(self):
        self.assertFalse(self.rpc('list')['scenarios_enabled'])
        with self.assertRaises(PermissionError):self.rpc('scenario_seed')
        self.bot.scenarios_enabled=True
        with self.assertRaises(PermissionError):self.rpc('scenario_seed',actor=4)
        self.rpc('scenario_seed');self.rpc('scenario_seed')
        s=self.rpc('scenario_status',id=self.d['id'])
        self.assertFalse(s['can_attach'])
        self.assertEqual(self.db.execute('SELECT count(*) FROM scenario_graphs').fetchone()[0],1)
        with self.assertRaises(PermissionError):self.rpc('scenario_attach',id=self.d['id'],version=s['deal_version'],graph_digest=s['latest']['digest'])
        self.assertEqual(self.calls,[])
    def test_preview_approval_replay_no_send(self):
        self.enable()
        p=self.rpc('scenario_preview',id=self.d['id'],event='begin',source_update=1)
        self.assertTrue(p['draft']['text'])
        self.assertEqual(self.rpc('scenario_status',id=self.d['id'])['instance']['state'],'new')
        args=dict(id=self.d['id'],event='begin',source_update=1,request_id='request_0000000001',fingerprint=p['fingerprint'])
        r=self.rpc('scenario_approve',**args)
        self.assertEqual(r['state'],'introduced')
        self.assertNotIn('draft',r)
        self.assertTrue(self.rpc('scenario_approve',**args)['replayed'])
        s=self.rpc('scenario_status',id=self.d['id'])
        self.assertEqual(len(s['history']['items']),1)
        self.assertIsNone(s['source_update'])
        self.assertEqual(self.calls,[])
    def test_refusal_and_disabled_after_attach(self):
        self.enable()
        with self.assertRaises(PermissionError):self.rpc('scenario_status',actor=4,id=self.d['id'])
        p=self.rpc('scenario_preview',id=self.d['id'],event='declined')
        self.assertIsNone(p['draft'])
        self.assertFalse(contact_blocked(self.db,2))
        self.rpc('scenario_approve',id=self.d['id'],event='declined',request_id='request_0000000001',fingerprint=p['fingerprint'])
        self.assertTrue(contact_blocked(self.db,2))
        self.assertEqual(self.calls,[])
        self.bot.scenarios_enabled=False
        with self.assertRaises(PermissionError):self.rpc('scenario_status',id=self.d['id'])
    def test_inbound_unknown_cannot_produce_draft(self):
        self.enable()
        with self.db:self.db.execute("UPDATE inbox SET state='unknown' WHERE update_id=1")
        p=self.rpc('scenario_preview',id=self.d['id'],event='begin')
        self.assertEqual(p['proposal']['reason'],'unresolved_inbound')
        self.assertIsNone(p['draft'])
