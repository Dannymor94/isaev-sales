import json
import sqlite3
import unittest
from pathlib import Path
from bot import Bot
from crm import dispatch
from test_topics_crm import TOKEN, sign

class ScenarioEditorTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.bot=Bot(lambda *a,**k:self.fail('Unexpected provider call'),self.db,-1001234567890,{1,4},{2},supervisors={1})
        self.bot.scenarios_enabled=True
        self.rpc('scenario_seed')
        self.spec=json.loads(Path(__file__).with_name('scenarios').joinpath('kizinka_v1.json').read_text())
        self.spec['version']=2
    def rpc(self,op,actor=1,**kw):return dispatch(self.bot,TOKEN,dict(init_data=sign(actor),op=op,**kw))
    def save(self,revision=None):return self.rpc('scenario_graph_save',spec=self.spec,revision=revision)
    def sim(self,events,**kw):
        args=dict(permission='granted',blocked=False,unresolved=False,closed=False)
        args.update(kw)
        return self.rpc('scenario_graph_simulate',spec=self.spec,events=events,**args)
    def test_constructor_save_simulate_publish(self):
        self.spec['states'].append('housing')
        self.spec['edges'].append(dict(source='new',event='question',target='housing',template='details'))
        g=self.save()
        self.assertEqual(self.rpc('scenario_graph_editor')['current']['revision'],0)
        trace=self.sim(['question','declined','begin'])
        self.assertEqual([x['target'] for x in trace['trace']],['housing','stopped','stopped'])
        self.assertEqual(trace['digest'],g['digest'])
        with self.assertRaises(ValueError):self.rpc('scenario_graph_publish',version=2,revision=0,digest=g['digest'])
        p=self.rpc('scenario_graph_publish',version=2,revision=0,digest=g['digest'],simulation=dict(events=['begin'],permission='granted',blocked=False,unresolved=False,closed=False))
        self.assertEqual(p['status'],'published')
        self.assertEqual(self.rpc('scenario_graph_editor')['current']['status'],'published')
        with self.assertRaises(ValueError):self.save(0)
    def test_stale_draft_and_scope(self):
        g=self.save()
        self.spec['edges'][0]['template']='interest'
        updated=self.save(0)
        with self.assertRaises(ValueError):self.save(0)
        with self.assertRaises(ValueError):self.rpc('scenario_graph_publish',version=2,revision=0,digest=g['digest'])
        with self.assertRaises(ValueError):self.rpc('scenario_graph_publish',version=2,revision=1,digest=g['digest'])
        self.assertEqual(updated['revision'],1)
        for op in ('scenario_graph_editor','scenario_graph_save','scenario_graph_simulate','scenario_graph_publish'):
            with self.assertRaises(PermissionError):self.rpc(op,actor=4,spec=self.spec,version=2,revision=1,digest=updated['digest'])
    def test_simulation_guard_and_no_writes(self):
        before=list(self.db.iterdump())
        for kw,action in [(dict(permission='unknown'),'review'),(dict(blocked=True),'stop'),(dict(unresolved=True),'review'),(dict(closed=True),'review')]:
            self.assertEqual(self.sim(['begin'],**kw)['trace'][0]['action'],action)
        with self.assertRaises(ValueError):self.sim(['begin']*41)
        with self.assertRaises(ValueError):self.sim(['send'])
        self.assertEqual(before,list(self.db.iterdump()))
    def test_invalid_graph_not_saved(self):
        self.spec['edges'].append(dict(self.spec['edges'][0]))
        with self.assertRaises(ValueError):self.save()
        self.assertEqual(len(self.rpc('scenario_graph_editor')['versions']),1)
