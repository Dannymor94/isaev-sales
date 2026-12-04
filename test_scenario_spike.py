import copy
import json
from pathlib import Path
import unittest
from scenario_spike import Context, compile_graph, load_graph, propose, simulate

class ScenarioSpikeTests(unittest.TestCase):
    def setUp(self):
        self.graph=load_graph()
        self.ctx=Context(permission='granted')
        self.spec=json.loads(Path(__file__).with_name('scenarios').joinpath('kizinka_v1.json').read_text())

    def test_deterministic_replay(self):
        events=['begin','interested','question','later','ready','declined','begin']
        first=simulate(self.graph,events,self.ctx)
        self.assertEqual(first,simulate(load_graph(),events,self.ctx))
        self.assertEqual([x.target for x in first],['introduced','interested','questions','deferred','ready','stopped','stopped'])
        self.assertEqual([x.action for x in first],['draft']*5+['stop','stop'])

    def test_guards_precede_graph(self):
        for state in self.graph.states:
            for event in self.spec['events']:
                x=propose(self.graph,state,event,Context(permission='granted',contact_blocked=True,delivery_unknown=True))
                self.assertEqual((x.action,x.target,x.template),('stop','stopped',None))
        for ctx,reason in [(Context(),'consent_required'),(Context(permission='granted',delivery_unknown=True),'unresolved_delivery'),(Context(permission='granted',deal_closed=True),'closed_deal')]:
            x=propose(self.graph,'new','begin',ctx)
            self.assertEqual((x.action,x.target,x.template,x.reason),('review','new',None,reason))

    def test_refusal_precedes_unknown_delivery(self):
        x=propose(self.graph,'new','declined',Context(delivery_unknown=True))
        self.assertEqual((x.action,x.target),('stop','stopped'))

    def test_ambiguity_or_missing_edge_does_not_move(self):
        for event in ('unclear','question'):
            x=propose(self.graph,'new',event,self.ctx)
            self.assertEqual((x.action,x.target,x.template),('review','new',None))

    def test_graph_validation(self):
        for change in ('duplicate','terminal_edge','missing_target','unknown_template','unreachable','unsafe_effect','override_refusal'):
            spec=copy.deepcopy(self.spec)
            if change=='duplicate':spec['edges'].append(copy.deepcopy(spec['edges'][0]))
            if change=='terminal_edge':spec['edges'][0]['source']='stopped'
            if change=='missing_target':spec['edges'][0]['target']='missing'
            if change=='unknown_template':spec['edges'][0]['template']='send'
            if change=='unreachable':spec['states'].append('orphan')
            if change=='unsafe_effect':spec['edges'][0]['send']=True
            if change=='override_refusal':spec['edges'][0]['event']='declined'
            with self.subTest(change=change),self.assertRaises(ValueError):compile_graph(spec)

    def test_graph_hash_changes_and_edges_are_immutable(self):
        spec=copy.deepcopy(self.spec)
        spec['version']+=1
        self.assertNotEqual(compile_graph(spec).digest,self.graph.digest)
        with self.assertRaises(TypeError):self.graph.edges[('new','begin')]=('ready','book')

    def test_invalid_context_fails_closed(self):
        with self.assertRaises(ValueError):propose(self.graph,'new','begin',Context(permission='granted',contact_blocked=1))
        with self.assertRaises(ValueError):propose(self.graph,'new','send',self.ctx)

    def test_proposals_have_no_delivery_effect(self):
        for state in self.graph.states:
            for event in self.spec['events']:
                x=propose(self.graph,state,event,self.ctx)
                self.assertIn(x.action,('draft','review','stop'))
                if x.action=='draft':
                    self.assertIsNotNone(x.template)
                    self.assertEqual(x.reason,'manager_confirmation_required')
                else:self.assertIsNone(x.template)
