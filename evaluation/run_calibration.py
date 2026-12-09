"""Compare the analytical engine with candidate labels and independent reference formulas.
No tuning, no control data, no accepted ground truth.
"""
import json,sys
from pathlib import Path
from collections import Counter
from finsec.analysis.engine import analyze
from finsec.analysis.registry import default_rules
from finsec.ingestion.csv_reader import parse_csv
ROOT=Path(__file__).resolve().parents[1]
BASE=ROOT/'evaluation/calibration_candidate1'
sys.path.insert(0,str(BASE))
from calibration_workbench.metrics import compare,_scores
from calibration_workbench.reference import evaluate,load_generated

def main():
    summary={'purpose':'calibration_diagnostic_not_acceptance','engine':'diagnostic-engine','rule_parameters_changed':False,'sets':{},'control_used':False}
    totals=Counter(); per={}
    for seed in (8001,8002,8003):
        data=(BASE/f'datasets/calibration_{seed}/transactions.csv').read_bytes();d=parse_csv(data);a=analyze(d,default_rules());pred={'engine_id':'finsec-diagnostic-engine','dataset_sha256':d.source_sha256,'status':a.status,'events':[{'rule_id':f.rule_id,'transaction_ids':f.transaction_ids} for r in a.rule_runs for f in r.findings]}
        t=json.loads((BASE/f'datasets/evaluation_{seed}/ground_truth.json').read_text());q=json.loads((BASE/f'datasets/evaluation_{seed}/review_queue.json').read_text());diag=compare(data,{x.transaction_id for x in d.transactions},t,pred,q)
        key=lambda e:(e['rule_id'],tuple(e['transaction_ids']))
        reference={key(e) for e in evaluate(load_generated(data))};actual={key(e) for e in pred['events']}
        summary['sets'][str(seed)]={'operation_count':len(d.transactions),'analysis_digest':a.analysis_digest,'status':a.status,'events':len(actual),'reference_events':len(reference),'reference_only':len(reference-actual),'engine_only':len(actual-reference),'diagnostic':diag}
        for rule,m in diag['per_rule'].items():
            c=per.setdefault(rule,Counter());c.update({k:m[k] for k in ('tp','fp','fn')})
        totals.update({k:diag['micro'][k] for k in ('tp','fp','fn')})
    summary['per_rule']={r:_scores(c['tp'],c['fp'],c['fn']) for r,c in per.items()}
    summary['micro']=_scores(totals['tp'],totals['fp'],totals['fn']);summary['label_status']='pending_independent_review'
    (ROOT/'docs/results/calibration_diagnostic.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'micro':summary['micro'],'per_rule':summary['per_rule'],'sets':{k:{j:v[j] for j in ('events','reference_events','reference_only','engine_only','status')} for k,v in summary['sets'].items()}},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
