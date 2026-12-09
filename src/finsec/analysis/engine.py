from __future__ import annotations
from finsec.domain.transactions import Dataset
from finsec.domain.findings import RuleSpec,AnalysisResult,AnalysisSummary,Limitation
from finsec.domain.types import digest
from .index import TxIndex
from .registry import validate_rules
from .budget import AnalysisBudget,Tracker
from .priority import apply_priority
from .rules import r01_large,r02_split,r03_transit,r04_cycle,r05_frequency,r07_repeat
ENGINE_VERSION='1.0.0'
EVALUATORS=dict(zip(('R-01','R-02','R-03','R-04','R-05','R-07'),(r01_large,r02_split,r03_transit,r04_cycle,r05_frequency,r07_repeat)))

def analyze(dataset:Dataset,rules:tuple[RuleSpec,...],budget:AnalysisBudget|None=None, cancel=None)->AnalysisResult:
    # Revalidate snapshot to detect mutation of nested collections.
    dataset=Dataset.model_validate(dataset.model_dump(mode='json'))
    rules=validate_rules(tuple(RuleSpec.model_validate(x.model_dump(mode='json')) for x in rules))
    index=TxIndex(dataset); tracker=Tracker(budget or AnalysisBudget(),cancel)
    runs=[]; facts={}
    for spec in rules:
        run,fs=EVALUATORS[spec.rule_id].evaluate(index,spec,tracker.rule())
        runs.append(run)
        for f in fs: facts[f.fact_id]=f
    runs=apply_priority(runs,index)
    findings=[f for r in runs for f in r.findings]
    flagged={i for f in findings for i in f.transaction_ids}
    status='partial' if any(r.status in ('partial','error') for r in runs) else 'complete'
    limitations=[Limitation(code=x.code,message=f'{r.rule_id}: {x.message}') for r in runs for x in r.limitations]
    if any(r.status!='complete' for r in runs): limitations.append(Limitation(code='PRIORITY_LIMITED',message='Приоритет по доступным результатам включённых правил.'))
    summary=AnalysisSummary(transaction_count=len(index.sorted),total_minor=sum(x.m for x in index.sorted),finding_count=len(findings),flagged_transaction_count=len(flagged),flagged_minor=sum(index.by_id[i].m for i in flagged))
    payload=dict(engine_version=ENGINE_VERSION,dataset_digest=dataset.dataset_digest,rule_runs=[r.model_dump(mode='json') for r in runs],facts=[facts[k].model_dump(mode='json') for k in sorted(facts)],summary=summary.model_dump(),status=status,limitations=[l.model_dump() for l in limitations])
    fingerprint=digest({'result':payload,'rules':[r.model_dump(mode='json') for r in rules]})
    return AnalysisResult.model_validate({**payload,'analysis_digest':fingerprint})
