import csv
import hashlib
import io
from collections import Counter
from datetime import datetime
import re
import pytest
from calibration_workbench.generator import GeneratorSpec,generate,write_artifacts,SCENARIOS,VERSION


def records(result): return list(csv.DictReader(io.StringIO(result.csv_bytes.decode('utf-8'))))

@pytest.mark.parametrize('size',[1,2,10,100,1000,3000,10000])
def test_contract(size):
    g=generate(GeneratorSpec(size,8001)); rows=records(g)
    assert len(rows)==size and len(g.csv_bytes)<=5_000_000
    ids={r['transaction_id'] for r in rows}
    assert len(ids)==size
    for r in rows:
        assert re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,63}',r['transaction_id'])
        assert r['sender_id']!=r['receiver_id'] and r['currency']=='RUB'
        assert re.fullmatch(r'[0-9]{1,12}\.[0-9]{2}',r['amount']) and int(r['amount'].replace('.',''))>0
        assert '2026-01-01T00:00:00Z'<=r['timestamp']<'2026-04-01T00:00:00Z'
        assert datetime.fromisoformat(r['timestamp']).utcoffset().total_seconds()==0
        assert len(r['description'])<=1024 and len(r['sender_name'])<=128 and len(r['receiver_name'])<=128
        assert all(not any(s in v for s in SCENARIOS) for v in r.values())
    assert hashlib.sha256(g.csv_bytes).hexdigest()==g.ground_truth['dataset_sha256']==g.review_queue['dataset_sha256']
    seen=set()
    for e in g.ground_truth['events']:
        tx=e['transaction_ids']; assert tx==sorted(set(tx)) and set(tx)<=ids
        key=(e['rule_id'],tuple(tx)); assert key not in seen; seen.add(key)
    episode_rows=[x for e in g.ground_truth['scenario_manifest'] for x in e['transaction_ids']]
    assert len(episode_rows)==len(set(episode_rows)) and set(episode_rows)<=ids
    assert len(episode_rows)<=size*45//100

@pytest.mark.parametrize('kwargs',[{'size':0},{'size':10001},{'size':True},{'size':1.1},{'seed':True},{'seed':'4'},{'scenario_ids':('bad',)},{'scenario_ids':('large_invoice','large_invoice')},{'scenario_ids':'large_invoice'},{'generator_version':'old'}])
def test_bad_spec(kwargs):
    with pytest.raises(ValueError): GeneratorSpec(**({'size':100,'seed':1}|kwargs))

@pytest.mark.parametrize('seed',[8001,8002,8003,-5])
def test_reproducibility(seed):
    a=generate(GeneratorSpec(1000,seed)); b=generate(GeneratorSpec(1000,seed)); assert a==b
    assert a.csv_bytes!=generate(GeneratorSpec(1000,seed+1)).csv_bytes

@pytest.mark.parametrize('name',SCENARIOS)
def test_scenario_switch(name):
    g=generate(GeneratorSpec(1000,33,(name,)))
    assert {e['scenario_id'] for e in g.ground_truth['scenario_manifest']}=={name}
    assert all(e['review_status']=='pending' for e in g.review_queue['episodes'])


def test_background_and_ambiguity():
    g=generate(GeneratorSpec(1000,8001)); rows=records(g)
    assert {e['scenario_id'] for e in g.ground_truth['scenario_manifest']}==set(SCENARIOS)
    assert len({e['sender_id'] for e in rows})<len(rows)//5
    assert max(Counter((e['sender_id'],e['receiver_id']) for e in rows).values())>2
    assert len({e['amount'] for e in rows})<len(rows)
    assert {'scenario_target','ambiguous_business'}=={e['category'] for e in g.review_queue['episodes']}
    assert not generate(GeneratorSpec(1000,2,())).ground_truth['events']


def test_output_separate_no_overwrite(tmp_path):
    p=tmp_path/'data'/'transactions.csv'; e=tmp_path/'evaluation'
    g=write_artifacts(GeneratorSpec(100,33),p,e)
    assert list(p.parent.iterdir())==[p] and (e/'ground_truth.json').is_file() and (e/'review_queue.json').is_file()
    with pytest.raises(FileExistsError): write_artifacts(GeneratorSpec(100,34),p,e)
    assert p.read_bytes()==g.csv_bytes
