import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from stable import contact_blocked
import scenario_store as store

class ScenarioStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path=Path(self.temp.name)/'test.sqlite3'
        self.db=sqlite3.connect(self.path)
        self.addCleanup(lambda:self.db.close())
        self.calls=[]
        self.bot=self.new_bot()
        self.msg(1,2,'Туры и ретриты')
        self.rpc('prospect_create',target_id=2,name='Synthetic',source='Test',direction='tours')
        self.rpc('prospect_event',target_id=2,version=0,kind='permission_granted',note='Synthetic evidence')
        self.deal=self.rpc('list')['deals'][0]['id']
        self.spec=json.loads(Path(__file__).with_name('scenarios').joinpath('kizinka_v1.json').read_text())
        self.graph=store.save_graph(self.bot,1,self.spec)
        store.publish_graph(self.bot,1,self.graph['graph_id'],1,0,self.graph['digest'])
        self.attach()
        self.calls.clear()
    def new_bot(self):
        bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},supervisors={1})
        store.migrate_scenarios(self.db)
        return bot
    def api(self,m,**kw):
        self.calls.append((m,kw));return {'message_id':len(self.calls)}
    def rpc(self,op,actor=1,**kw):return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def msg(self,n,uid,text):
        self.bot.handle({'update_id':n,'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid,'first_name':'Test'},'message_id':n,'text':text}})
    def attach(self):
        d=next(x for x in self.rpc('list')['deals'] if x['id']==self.deal)
        return store.attach(self.bot,1,self.deal,d['version'],self.graph['digest'])
    def preview(self,event='begin',source=None,actor=1):
        return store.preview(self.bot,actor,self.deal,event,source)
    def approve(self,p,key='request_0000000001',actor=1):
        return store.approve(self.bot,actor,self.deal,p['proposal']['event'],p['source_update'],key,p['fingerprint'])
    def test_restart_idempotency_and_conflict(self):
        p=self.preview(source=1)
        self.assertEqual(self.approve(p)['state'],'introduced')
        self.db.close();self.db=sqlite3.connect(self.path);self.bot=self.new_bot()
        self.assertTrue(self.approve(p)['replayed'])
        self.assertEqual(len(store.history(self.bot,1,self.deal)['items']),1)
        with self.assertRaises(ValueError):self.approve(self.preview('interested'))
        with self.assertRaises(ValueError):self.preview('interested',1)
        self.assertEqual(self.calls,[])
    def test_stale_on_new_message_and_ownership(self):
        p=self.preview(source=1)
        self.msg(2,2,'Synthetic new question')
        with self.assertRaises(ValueError):self.approve(p)
        with self.assertRaises(ValueError):self.preview(source=1)
        d=self.rpc('list')['deals'][0]
        self.rpc('assign',id=self.deal,version=d['version'],profile_version=d['profile_version'],operator_id=4)
        p=self.preview(actor=4)
        d=self.rpc('list')['deals'][0]
        self.rpc('assign',id=self.deal,version=d['version'],profile_version=d['profile_version'],operator_id=1)
        with self.assertRaises(PermissionError):self.approve(p,actor=4)
    def test_stop_atomic_and_no_resume(self):
        p=self.preview()
        self.assertEqual(self.approve(p)['state'],'introduced')
        q=self.preview('declined')
        self.assertFalse(contact_blocked(self.db,2))
        self.assertEqual(self.approve(q,'request_0000000002')['state'],'stopped')
        self.assertTrue(contact_blocked(self.db,2))
        self.msg(2,2,'/resume')
        self.assertEqual(self.preview('begin')['proposal']['action'],'stop')
        self.assertEqual(len(store.history(self.bot,1,self.deal)['items']),2)
    def test_guard_changes_invalidate_approval(self):
        p=self.preview()
        with self.db:
            self.db.execute("INSERT INTO inbox(update_id,state) VALUES (99,'unknown')")
            self.db.execute("INSERT INTO outbox VALUES (99,1,'copyMessage',2,'unknown',NULL)")
        with self.assertRaises(ValueError):self.approve(p)
        q=self.preview()
        self.assertEqual(q['proposal']['reason'],'unresolved_delivery')
        self.assertEqual(self.approve(q)['action'],'review')
        self.assertEqual(self.calls,[])
    def test_graph_version_pinned_and_permissions(self):
        self.spec['version']=2
        with self.assertRaises(PermissionError):store.save_graph(self.bot,4,self.spec)
        g=store.save_graph(self.bot,1,self.spec)
        with self.assertRaises(ValueError):store.publish_graph(self.bot,1,g['graph_id'],2,1,g['digest'])
        store.publish_graph(self.bot,1,g['graph_id'],2,0,g['digest'])
        self.assertEqual(self.preview()['proposal']['graph_digest'],self.graph['digest'])
        with self.assertRaises(ValueError):self.attach()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db:self.db.execute("UPDATE scenario_graphs SET actor_id=4 WHERE status='published'")
        with self.assertRaises(PermissionError):store.history(self.bot,4,self.deal)
    def test_no_cross_deal_source_and_rollback(self):
        self.msg(2,3,'Туры и ретриты')
        with self.assertRaises(ValueError):self.preview(source=2)
        p=self.preview('declined')
        # Force journal insert failure: refusal and instance change must roll back together.
        with self.db:self.db.execute("CREATE TRIGGER test_fail BEFORE INSERT ON scenario_transitions BEGIN SELECT RAISE(ABORT,'test'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.approve(p)
        self.assertFalse(contact_blocked(self.db,2))
        self.assertEqual(self.preview()['instance_version'],0)
        self.assertEqual(store.history(self.bot,1,self.deal)['items'],[])
    def test_source_review_can_be_reconsidered_once(self):
        p=self.preview('unclear',1)
        self.assertEqual(self.approve(p)['action'],'review')
        p=self.preview('begin',1)
        self.assertEqual(self.approve(p,'request_0000000002')['action'],'draft')
        with self.assertRaises(ValueError):self.preview('interested',1)
