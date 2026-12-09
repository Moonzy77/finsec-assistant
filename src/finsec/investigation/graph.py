from collections import defaultdict
from finsec.domain.cases import GraphData,GraphNode,GraphEdge,ParticipantCard
from finsec.domain.errors import DomainError

PRIORITY={'low':0,'medium':1,'high':2}
def aggregate(dataset,scope_tx_ids,findings,scope='dataset'):
    ids=set(scope_tx_ids); txs=[x for x in dataset.transactions if x.transaction_id in ids]
    if len(txs)!=len(ids): raise DomainError('SELECTION_INVALID','Неизвестные операции')
    facts=defaultdict(set); priorities={f.finding_id:f.priority for f in findings}
    for f in findings:
        for i in f.transaction_ids:
            if i in ids: facts[i].add(f.finding_id)
    people=defaultdict(lambda:{'names':set(),'in_count':0,'out_count':0,'in_minor':0,'out_minor':0,'peers':set(),'ids':set(),'findings':set()})
    edges=defaultdict(lambda:{'ids':[],'total':0,'findings':set()})
    for x in txs:
        a,b=x.sender_id,x.receiver_id; i=x.transaction_id
        for p,other,direction,name in ((a,b,'out',x.sender_name),(b,a,'in',x.receiver_name)):
            obj=people[p]
            if name: obj['names'].add(name)
            obj[direction+'_count']+=1; obj[direction+'_minor']+=x.amount_minor; obj['peers'].add(other);obj['ids'].add(i);obj['findings'].update(facts[i])
        e=edges[a,b];e['ids'].append(i);e['total']+=x.amount_minor;e['findings'].update(facts[i])
    nodes=[]; cards=[]
    for p,obj in sorted(people.items()):
        totals={k:obj[k] for k in ('in_count','out_count','in_minor','out_minor')}
        names=sorted(obj['names']); display=names[0] if len(names)==1 else p
        nodes.append(GraphNode(participant_id=p,display_name=display,**totals))
        cards.append(ParticipantCard(participant_id=p,name_variants=names,scope=scope,counterparties=sorted(obj['peers']),transaction_ids=sorted(obj['ids']),finding_ids=sorted(obj['findings']),**totals))
    result=[]
    for (a,b),e in sorted(edges.items()):
        pr=max((priorities[i] for i in e['findings']),key=PRIORITY.get,default=None)
        result.append(GraphEdge(sender_id=a,receiver_id=b,tx_ids=sorted(e['ids']),count=len(e['ids']),total_minor=e['total'],finding_ids=sorted(e['findings']),priority=pr))
    return GraphData(scope=scope,nodes=nodes,edges=result),cards

def build_graph(dataset,scope_tx_ids,findings,scope='dataset')->GraphData:
    return aggregate(dataset,scope_tx_ids,findings,scope)[0]
