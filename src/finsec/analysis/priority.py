from collections import defaultdict

def apply_priority(runs,index):
    by_tx=defaultdict(set)
    for run in runs:
        for f in run.findings:
            for i in f.transaction_ids: by_tx[i].add(f.rule_id)
    result=[]
    for run in runs:
        findings=[]
        for f in run.findings:
            amount=sum(index.by_id[i].m for i in f.transaction_ids)
            overlap=any(len(by_tx[i])>1 for i in f.transaction_ids)
            base='medium' if f.rule_id in ('R-01','R-03','R-04') else 'low'
            raised=amount>=50_000_000 or overlap
            priority=('high' if base=='medium' else 'medium') if raised else base
            reason='Базовый приоритет'+('; сумма уникальных операций события ≥ 500 000 RUB' if amount>=50_000_000 else '')+('; операция входит в событие другого правила' if overlap else '')
            findings.append(f.model_copy(update={'priority':priority,'priority_reason':reason}))
        result.append(run.model_copy(update={'findings':findings}))
    return result
