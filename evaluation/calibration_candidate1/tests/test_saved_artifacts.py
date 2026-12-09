import json
from pathlib import Path
from collections import Counter
import pytest
from calibration_workbench.generator import GeneratorSpec,generate
from calibration_workbench.reference import evaluate,load_generated
from calibration_workbench.metrics import compare

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('seed,size',[(8001,1000),(8002,1000),(8003,3000)])
def test_saved_calibration(seed,size):
    g=generate(GeneratorSpec(size,seed))
    p=ROOT/f'datasets/calibration_{seed}/transactions.csv'
    assert p.read_bytes()==g.csv_bytes
    truth=json.loads((ROOT/f'datasets/evaluation_{seed}/ground_truth.json').read_text())
    review=json.loads((ROOT/f'datasets/evaluation_{seed}/review_queue.json').read_text())
    assert truth==g.ground_truth and review==g.review_queue
    pred=json.loads((ROOT/f'results/reference_{seed}.json').read_text())
    rows=load_generated(g.csv_bytes)
    assert pred['events']==evaluate(rows)
    assert json.loads((ROOT/f'results/diagnostic_{seed}.json').read_text())==compare(g.csv_bytes,{x.id for x in rows},truth,pred,review)


def test_legacy_fin001_reference():
    data=(ROOT/'datasets/legacy_FIN001/transactions.csv').read_bytes()
    observed=evaluate(load_generated(data))
    assert observed==json.loads((ROOT/'results/reference_FIN001_existing_csv.json').read_text())['events']
    # Expected event counts for the reference implementation.
    assert Counter(e['rule_id'] for e in observed)=={'R-01':9,'R-02':8,'R-03':21,'R-04':6,'R-05':7,'R-07':14}
