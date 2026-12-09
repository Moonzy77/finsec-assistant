from __future__ import annotations
from dataclasses import dataclass
from fractions import Fraction
from finsec.domain.findings import Fact, Finding, RuleRun, Limitation
from finsec.domain.types import Ratio,digest
from finsec.analysis.budget import LimitReached

@dataclass(frozen=True,slots=True)
class Value:
    kind:str
    method:str
    value:int|Fraction|str
    sources:tuple[str,...]

class Collector:
    def __init__(self,index,spec,budget):
        self.index=index; self.spec=spec; self.budget=budget
        self.findings=[]; self.facts=[]; self.keys=set(); self.insufficient=set(); self.evaluated=0
    def emit(self,rows,values):
        # Reserve links before creating the final event/fact objects.
        ids=tuple(sorted(x.id for x in rows))
        if ids in self.keys: return
        self.budget.charge(events=1,links=len(ids)+sum(len(v.sources) for v in values))
        rule=self.spec.rule_id; params=self.spec.parameters
        fid='F-'+digest(dict(rule_id=rule,rule_version=self.spec.version,parameters=params.model_dump(mode='json'),transaction_ids=list(ids)))
        fs=[]
        for v in values:
            val=Ratio.of(v.value) if isinstance(v.value,Fraction) else v.value
            unit={'amount_minor':'коп.','count':'шт.','duration_seconds':'с','ratio':'отношение','text':'текст','utc':'UTC'}[v.kind]
            source=sorted(set(v.sources))
            key=dict(scope='finding',kind=v.kind,method=v.method,source_tx_ids=source,rule_id=rule,value=val.model_dump() if isinstance(val,Ratio) else val,unit=unit,input_digest=self.index.dataset.dataset_digest)
            fs.append(Fact(fact_id='K-'+digest(key),kind=v.kind,value=val,unit=unit,scope='finding',source_tx_ids=source,rule_id=rule,method=v.method))
        finding=Finding(finding_id=fid,rule_id=rule,rule_version=self.spec.version,transaction_ids=list(ids),participant_ids=sorted({i for x in rows for i in (x.a,x.b)}),fact_ids=list(dict.fromkeys(f.fact_id for f in fs)),parameters=params,reason_code=rule+'-MATCH',priority='low',priority_reason='base')
        self.keys.add(ids); self.findings.append(finding); self.facts.extend(fs)
    def finish(self,fn):
        status='complete'; limitations=[]
        if not self.spec.enabled: status='disabled'
        else:
            try: fn(self.index,self.spec.parameters,self.budget,self)
            except LimitReached as e:
                status='partial'; limitations.append(Limitation(code=str(e),message='Проверка не завершена: достигнут ресурсный предел.'))
        if self.insufficient: limitations.append(Limitation(code='INSUFFICIENT_HISTORY',message='Недостаточно предшествующей истории для части операций.'))
        return RuleRun(rule_id=self.spec.rule_id,version=self.spec.version,status=status,evaluated_count=self.evaluated,insufficient_history_count=len(self.insufficient),insufficient_tx_ids=sorted(self.insufficient),limitations=limitations,findings=sorted(self.findings,key=lambda f:f.transaction_ids),diagnostics=self.budget.diagnostics()),self.facts

def ids(rows): return tuple(x.id for x in rows)
def amount(method,value,rows): return Value('amount_minor',method,value,ids(rows))
def count(method,value,rows): return Value('count',method,value,ids(rows))
def duration(method,value,rows): return Value('duration_seconds',method,value,ids(rows))
def ratio(method,value,rows): return Value('ratio',method,Fraction(value),ids(rows))
def text(method,value,rows): return Value('text',method,value,ids(rows))
