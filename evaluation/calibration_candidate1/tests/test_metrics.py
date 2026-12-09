from copy import deepcopy
import pytest
from calibration_workbench.generator import generate,GeneratorSpec
from calibration_workbench.metrics import compare
from calibration_workbench.reference import load_generated

@pytest.fixture
def context():
    g=generate(GeneratorSpec(1000,8001)); ids={x.id for x in load_generated(g.csv_bytes)}
    pred={'dataset_sha256':g.ground_truth['dataset_sha256'],'engine_id':'test','status':'complete','events':deepcopy(g.ground_truth['events'])}
    return g,ids,pred


def run(c):
    g,ids,pred=c; return compare(g.csv_bytes,ids,g.ground_truth,pred,g.review_queue)


def test_exact(context):
    r=run(context); assert r['micro']['f1']==1 and r['purpose']=='diagnostic_only_not_acceptance'


def test_duplicate_prediction(context):
    p=context[2]; p['events'].append(p['events'][0]); r=run(context)
    assert r['micro']['fp']==1 and r['duplicate_predictions']==1


def test_order_irrelevant(context):
    for e in context[2]['events']: e['transaction_ids'].reverse()
    assert run(context)['micro']['f1']==1


def test_missing_prediction(context):
    context[2]['events'].pop(); assert run(context)['micro']['fn']==1

@pytest.mark.parametrize('defect',['hash','partial','unknown_id','duplicate_id','unknown_rule','missing_engine'])
def test_reject(context,defect):
    p=context[2]
    if defect=='hash': p['dataset_sha256']='0'*64
    elif defect=='partial': p['status']='partial'
    elif defect=='unknown_id': p['events'][0]['transaction_ids']=['UNKNOWN']
    elif defect=='duplicate_id': p['events'][0]['transaction_ids']*=2
    elif defect=='unknown_rule': p['events'][0]['rule_id']='R-08'
    elif defect=='missing_engine': p.pop('engine_id')
    with pytest.raises(ValueError): run(context)


def test_empty_metrics():
    g=generate(GeneratorSpec(20,1,())); ids={x.id for x in load_generated(g.csv_bytes)}
    p={'dataset_sha256':g.ground_truth['dataset_sha256'],'engine_id':'test','status':'complete','events':[]}
    r=compare(g.csv_bytes,ids,g.ground_truth,p,g.review_queue)
    assert r['micro']['precision'] is None and r['micro']['recall'] is None and r['micro']['f1'] is None
