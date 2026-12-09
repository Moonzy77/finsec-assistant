from finsec.domain.cases import CaseViews,ViewFilters
from finsec.domain.errors import DomainError
from .graph import aggregate

def timeline(dataset,tx_ids):
    ids=set(tx_ids)
    rows=[x for x in dataset.transactions if x.transaction_id in ids]
    if len(rows)!=len(ids): raise DomainError('SELECTION_INVALID','Неизвестные операции')
    return sorted(rows,key=lambda x:(x.timestamp,x.transaction_id))

def build_views(case,scope='dataset',filters=None):
    if not case.dataset: raise DomainError('EMPTY_DATASET','Нет операций')
    if scope=='dataset': ids={x.transaction_id for x in case.dataset.transactions}
    elif scope=='selection' and case.selection and case.selection.status=='confirmed': ids=set(case.selection.confirmed_tx_ids)
    else: raise DomainError('SELECTION_INVALID','Нет подтверждённых материалов')
    filters=filters or ViewFilters(); rows=timeline(case.dataset,ids); original=len(rows)
    if filters.participant_id: rows=[x for x in rows if filters.participant_id in (x.sender_id,x.receiver_id)]
    if filters.transaction_ids is not None:
        subset=set(filters.transaction_ids); rows=[x for x in rows if x.transaction_id in subset]
    visible={x.transaction_id for x in rows}; findings=[f for r in case.analysis.rule_runs for f in r.findings] if case.analysis else []
    full=[]; partial=[]
    for f in findings:
        fs=set(f.transaction_ids)
        if fs<=visible: full.append(f)
        elif fs&visible: partial.append(f)
    graph,cards=aggregate(case.dataset,visible,findings,scope)
    return CaseViews(scope=scope,scope_transaction_count=original,visible_transaction_count=len(visible),graph=graph,participants=cards,timeline=rows,full_findings=full,partial_findings=partial)
