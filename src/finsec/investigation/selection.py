from collections import defaultdict
from finsec.domain.cases import Selection
from finsec.domain.errors import DomainError
from finsec.analysis.index import TxIndex,EMPTY

def propose_materials(analysis,seed_finding_ids,dataset)->Selection:
    if analysis.dataset_digest!=dataset.dataset_digest or analysis.status=='error': raise DomainError('STALE_RESULT','Нет актуального анализа')
    findings={f.finding_id:f for r in analysis.rule_runs for f in r.findings}
    seeds=sorted(findings if seed_finding_ids is None else set(seed_finding_ids))
    if not set(seeds)<=findings.keys(): raise DomainError('SELECTION_INVALID','Неизвестный признак')
    index=TxIndex(dataset); ids=set(); ranges=defaultdict(list)
    for key in seeds:
        f=findings[key]; rows=[index.by_id[i] for i in f.transaction_ids]; ids.update(f.transaction_ids)
        lo=min(x.t for x in rows)-86400; hi=max(x.t for x in rows)+86400
        for p in f.participant_ids: ranges[p].append((lo,hi))
    # Merge overlapping time ranges for each participant, preserving one-hop semantics.
    for p,intervals in ranges.items():
        merged=[]
        for lo,hi in sorted(intervals):
            if merged and lo<=merged[-1][1]: merged[-1]=(merged[-1][0],max(hi,merged[-1][1]))
            else: merged.append((lo,hi))
        for s in (index.incoming.get(p,EMPTY),index.outgoing.get(p,EMPTY)):
            for lo,hi in merged:
                l,r=s.bounds(lo,hi); ids.update(x.id for x in s.rows[l:r])
    return Selection(seed_finding_ids=seeds,proposed_tx_ids=sorted(ids),confirmed_tx_ids=[],status='proposed',basis_analysis_digest=analysis.analysis_digest)

def confirm_materials(selection,tx_ids,dataset)->Selection:
    ids=sorted(set(tx_ids)); valid={x.transaction_id for x in dataset.transactions}
    if not ids or not set(ids)<=valid: raise DomainError('SELECTION_INVALID','Выберите непустой набор существующих операций')
    return Selection(seed_finding_ids=selection.seed_finding_ids,proposed_tx_ids=selection.proposed_tx_ids,confirmed_tx_ids=ids,status='confirmed',basis_analysis_digest=selection.basis_analysis_digest)
