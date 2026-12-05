"""V0.8 offline deterministic scenario spike. No DB, API, LLM or send effects."""
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
from types import MappingProxyType

TEMPLATES=frozenset(('first','interest','site','bot','details','later','book'))
EVENTS=frozenset(('begin','interested','program_requested','invite_requested','question','later','ready','declined','unclear'))
GUARDED_EVENTS=frozenset(('declined','unclear'))
MAX_GRAPH_BYTES=64*1024

@dataclass(frozen=True)
class Graph:
    id: str
    version: int
    digest: str
    initial: str
    states: frozenset
    terminal: frozenset
    edges: object

@dataclass(frozen=True)
class Context:
    # Must be derived from authoritative CRM at evaluation and approval, never from LLM.
    permission: str = 'unknown'
    contact_blocked: bool = False
    delivery_unknown: bool = False
    deal_closed: bool = False

@dataclass(frozen=True)
class Proposal:
    graph_digest: str
    source: str
    event: str
    target: str
    action: str
    template: str | None
    reason: str

def valid_name(value):
    return isinstance(value,str) and re.fullmatch(r'[a-z][a-z0-9_]{0,63}',value) is not None

def compile_graph(data):
    keys={'schema','id','version','initial','states','terminal','events','edges'}
    if not isinstance(data,dict) or set(data)!=keys or type(data['schema']) is not int or data['schema']!=1:
        raise ValueError('Invalid graph schema')
    if not valid_name(data['id']) or type(data['version']) is not int or data['version']<1:
        raise ValueError('Invalid graph identity')
    for key in ('states','terminal','events'):
        items=data[key]
        if not isinstance(items,list) or not items or len(items)>128 or not all(valid_name(x) for x in items) or len(set(items))!=len(items):
            raise ValueError('Invalid '+key)
    states,terminal,events=map(lambda k:frozenset(data[k]),('states','terminal','events'))
    initial=data['initial']
    if not valid_name(initial) or initial not in states-terminal or terminal!=frozenset(('stopped',)) or not terminal<=states or events!=EVENTS:
        raise ValueError('Invalid initial/terminal/event contract')
    edges={}
    rows=data['edges']
    if not isinstance(rows,list) or len(rows)>1024:
        raise ValueError('Invalid edges')
    for edge in rows:
        if not isinstance(edge,dict) or set(edge)!={'source','event','target','template'} or not all(valid_name(x) for x in edge.values()):
            raise ValueError('Invalid edge')
        source,event,target,template=(edge[k] for k in ('source','event','target','template'))
        if source not in states-terminal or target not in states-terminal or event not in events-GUARDED_EVENTS or template not in TEMPLATES:
            raise ValueError('Invalid edge reference')
        key=(source,event)
        if key in edges:raise ValueError('Ambiguous transition')
        edges[key]=(target,template)
    if (initial,'begin') not in edges:raise ValueError('Missing initial transition')
    reachable={initial,'stopped'}
    while True:
        expanded=reachable|{target for (source,_),(target,_) in edges.items() if source in reachable}
        if expanded==reachable:break
        reachable=expanded
    if reachable!=states:raise ValueError('Unreachable states')
    canonical=json.dumps(data,sort_keys=True,ensure_ascii=True,separators=(',',':')).encode()
    if len(canonical)>MAX_GRAPH_BYTES:raise ValueError('Graph too large')
    return Graph(data['id'],data['version'],sha256(canonical).hexdigest(),initial,states,terminal,MappingProxyType(edges))

def load_graph(path=None):
    path=Path(path) if path is not None else Path(__file__).with_name('scenarios')/'kizinka_v1.json'
    with path.open('rb') as stream:
        raw=stream.read(MAX_GRAPH_BYTES+1)
    if len(raw)>MAX_GRAPH_BYTES:raise ValueError('Graph too large')
    def strict_pairs(pairs):
        out={}
        for key,value in pairs:
            if key in out:raise ValueError('Duplicate JSON key')
            out[key]=value
        return out
    return compile_graph(json.loads(raw,object_pairs_hook=strict_pairs))

def propose(graph,state,event,context):
    if not isinstance(context,Context) or context.permission not in ('unknown','granted','declined') or any(type(x) is not bool for x in (context.contact_blocked,context.delivery_unknown,context.deal_closed)):
        raise ValueError('Invalid context')
    if not valid_name(state) or state not in graph.states:raise ValueError('Invalid state')
    if not valid_name(event) or event not in EVENTS:raise ValueError('Invalid event')
    def result(target,action,reason,template=None):
        return Proposal(graph.digest,state,event,target,action,template,reason)
    # Safety decisions cannot be overridden by graph content or a classifier.
    if state in graph.terminal or event=='declined' or context.contact_blocked or context.permission=='declined':
        return result('stopped','stop','refusal_or_terminal')
    if context.delivery_unknown:return result(state,'review','unresolved_delivery')
    if context.deal_closed:return result(state,'review','closed_deal')
    if context.permission!='granted':return result(state,'review','consent_required')
    if event=='unclear':return result(state,'review','unclear_intent')
    edge=graph.edges.get((state,event))
    if not edge:return result(state,'review','no_transition')
    target,template=edge
    return result(target,'draft','manager_confirmation_required',template)

def simulate(graph,events,context):
    """Synthetic replay only. Advancing draft states here simulates manager approval."""
    state=graph.initial
    trace=[]
    for event in events:
        item=propose(graph,state,event,context)
        trace.append(item)
        if item.action in ('draft','stop'):state=item.target
    return tuple(trace)

if __name__=='__main__':
    from dataclasses import asdict
    graph=load_graph()
    trace=simulate(graph,['begin','interested','question','later','ready','declined','begin'],Context(permission='granted'))
    print(json.dumps([asdict(x) for x in trace],indent=2,ensure_ascii=False))
