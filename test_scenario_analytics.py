import json
import sqlite3
import unittest
from pathlib import Path
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign
from stable import set_contact

class ScenarioAnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.calls=[]
        self.bot=Bot(self.api,self.db,-1001234567890,{1,4},{2,3},supervisors={1})
        self.bot.scenarios_enabled=True
        self.rpc('scenario_seed')
        for uid in (2,3):
            self.bot.handle({'update_id':uid,'message':{'chat':{'id':uid,'type':'private'},'from':{'id':uid,'first_name':'Test'},'message_id':uid,'text':'Туры и ретриты'}})
            self.rpc('prospect_create',target_id=uid,name='Synthetic',source='Test',direction='tours')
            self.rpc('prospect_event',target_id=uid,version=0,kind='permission_granted',note='Synthetic evidence')
        self.deals={d['client_id']:d['id'] for d in self.rpc('list')['deals']}
        self.attach(2)
        spec=json.loads(Path(__file__).with_name('scenarios').joinpath('kizinka_v1.json').read_text())
        spec['version']=2
        g=self.rpc('scenario_graph_save',spec=spec,revision=None)
        self.rpc('scenario_graph_publish',version=2,revision=g['revision'],digest=g['digest'],simulation=dict(events=['begin'],permission='granted',blocked=False,unresolved=False,closed=False))
        self.attach(3)
        self.calls.clear()
    def api(self,m,**kw):
        self.calls.append((m,kw));return {'message_id':len(self.calls)}
    def rpc(self,op,actor=1,**kw):
        return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def attach(self,uid):
        d=self.deals[uid];s=self.rpc('scenario_status',id=d)
        self.rpc('scenario_attach',id=d,version=s['deal_version'],graph_digest=s['latest']['digest'])
    def approve(self,uid,event,request):
        d=self.deals[uid];p=self.rpc('scenario_preview',id=d,event=event)
        return self.rpc('scenario_approve',id=d,event=event,source_update=None,request_id=request,fingerprint=p['fingerprint'])
    def report(self,**kw):return self.rpc('scenario_analytics',**kw)
    def test_scoped_read_only_and_versions(self):
        before=list(self.db.iterdump())
        r=self.report()
        self.assertEqual(r['instances'],2)
        self.assertEqual(r['versions'],[2,1])
        self.assertEqual(self.report(version=1)['instances'],1)
        self.assertEqual(self.report(version=2)['instances'],1)
        with self.assertRaises(PermissionError):self.report(actor=4)
        with self.assertRaises(ValueError):self.report(version=True)
        with self.assertRaises(ValueError):self.report(version=99)
        self.bot.scenarios_enabled=False
        with self.assertRaises(PermissionError):self.report()
        self.assertEqual(before,list(self.db.iterdump()))
        self.assertEqual(self.calls,[])
    def test_decisions_are_not_sales_and_repeated_edges(self):
        self.approve(2,'begin','request_0000000001')
        self.approve(2,'interested','request_0000000002')
        self.approve(2,'question','request_0000000003')
        self.approve(2,'interested','request_0000000004')
        self.approve(2,'question','request_0000000005')
        self.approve(2,'unclear','request_0000000006')
        r=self.report()
        self.assertEqual((r['draft'],r['review'],r['won'],r['paid_rub']),(5,1,0,0))
        x=next(x for x in r['edges'] if x['source']=='interested' and x['target']=='questions')
        self.assertEqual((x['decisions'],x['distinct_deals'],x['source_reached']),(2,1,1))
        self.assertEqual(r['review_reasons'],{'unclear_intent':1})
        d=next(x for x in self.rpc('list')['deals'] if x['id']==self.deals[2])
        v=self.rpc('quote',id=d['id'],version=d['version'],product_id=None,price_rub=1000)['version']
        v=self.rpc('payment',id=d['id'],version=v,amount_rub=500,note='Synthetic')['version']
        self.rpc('stage',id=d['id'],version=v,stage='won')
        r=self.report()
        self.assertEqual((r['won'],r['paid_rub'],r['draft']),(1,500,5))
    def test_external_refusal_idle_and_allowlist(self):
        with self.db:
            self.db.execute("UPDATE scenario_instances SET created_at='2000-01-01 00:00:00'")
            set_contact(self.db,2,1,True,'synthetic')
            set_contact(self.db,2,2,False,'synthetic resume')
        r=self.report()
        self.assertEqual((r['effective_stopped'],r['stop'],r['idle']),(1,0,1))
        self.assertEqual(next(x for x in r['states'] if x['version']==1 and x['state']=='stopped')['current'],1)
        self.bot.testers.remove(2)
        r=self.report()
        self.assertEqual((r['instances'],r['effective_stopped'],r['idle']),(1,0,1))
        self.assertEqual(self.calls,[])
