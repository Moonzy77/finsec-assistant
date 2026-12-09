from itertools import permutations
import random
from pathlib import Path
from threading import Event
import pytest
from finsec.analysis.engine import analyze
from finsec.analysis.registry import default_rules
from finsec.analysis.budget import AnalysisBudget
from finsec.domain.errors import DomainError
from finsec.ingestion.csv_reader import load_csv
from calibration_workbench.reference import evaluate,load_generated
from conftest import make_csv
DAY=86400;HOUR=3600

def one(dataset,rule,rows):
    specs=tuple(r.model_copy(update={'enabled':r.rule_id==rule}) for r in default_rules())
    a=analyze(dataset(rows),specs)
    assert a.status=='complete'
    return next(r for r in a.rule_runs if r.rule_id==rule)

# Independently stated positive, negative, and boundary scenarios.
@pytest.mark.parametrize('history,amount,expect',[(5,10000000,True),(6,10000000,True),(7,20000000,True),(5,10000001,True),(10,10000000,True),(4,10000000,False),(0,10000000,False),(5,9999999,False),(5,999999,False),(6,1,False)])
def test_r01_history(dataset,history,amount,expect):
    rows=[(i,'A','B',1000000) for i in range(history)]+[(100,'A','C',amount)]
    assert bool(one(dataset,'R-01',rows).findings)==expect
@pytest.mark.parametrize('offset,base,amount,expected',[(-30*DAY,2000000,10000000,True),(-30*DAY-1,2000000,10000000,False),(-100,2000001,10000000,False),(-100,2000001,10000005,True),(0,1000000,10000000,False)])
def test_r01_bound(dataset,offset,base,amount,expected):
    rows=[(offset,'A','B',base)]+[(-10+i,'A','B',base) for i in range(4)]+[(0,'A','C',amount)]
    assert bool(one(dataset,'R-01',rows).findings)==expected
@pytest.mark.parametrize('count,span,amount,expect',[(3,10,4000000,True),(4,20,3000000,True),(5,30,2000000,True),(3,0,4000000,True),(4,100,4000000,True),(2,0,6000000,False),(3,10,1000000,False),(3,10,10000000,False),(3,DAY+1,4000000,False),(2,10,9999999,False),(3,DAY,4000000,True),(3,DAY+1,3333334,False),(4,10,2500000,True),(3,10,3333333,False),(3,DAY,9999999,True)])
def test_r02(dataset,count,span,amount,expect):
    rows=[(i*span//(count-1),'A','B',amount) for i in range(count)];assert bool(one(dataset,'R-02',rows).findings)==expect
@pytest.mark.parametrize('m1,m2,delay,receiver,expect',[(2000000,2000000,1,'C',True),(2000000,2100000,10,'C',True),(2000000,1900000,20,'D',True),(3000000,3000000,HOUR,'C',True),(5000000,5050000,10,'E',True),(999999,999999,10,'C',False),(2000000,2000000,0,'C',False),(2000000,2000000,1,'A',False),(2000000,2000000,DAY+1,'C',False),(2000000,2500000,10,'C',False),(1000000,900000,DAY,'C',True),(1000000,1100000,DAY,'C',True),(1000000,1100001,DAY,'C',False),(1000000,899999,DAY,'C',False),(1000000,1000000,1,'C',True)])
def test_r03(dataset,m1,m2,delay,receiver,expect):
    assert bool(one(dataset,'R-03',[(0,'A','B',m1),(delay,'B',receiver,m2)]).findings)==expect
@pytest.mark.parametrize('length,span,first,last,expect',[(3,10,2000000,2000000,True),(4,20,2000000,2000000,True),(3,1*DAY,2000000,2100000,True),(4,2*DAY,4000000,3800000,True),(3,20,3000000,3000000,True),(2,20,2000000,2000000,False),(5,20,2000000,2000000,False),(3,0,2000000,2000000,False),(3,3*DAY+1,2000000,2000000,False),(3,20,999999,999999,False),(3,3*DAY,1000000,800000,True),(4,3*DAY,1000000,1200000,True),(3,3*DAY,1000000,1200001,False),(3,3*DAY,1000000,799999,False),(3,2,1000000,1000000,True)])
def test_r04(dataset,length,span,first,last,expect):
    rows=[(i*span//(length-1),chr(65+i),chr(65+(i+1)%length),last if i==length-1 else first) for i in range(length)]
    assert bool(one(dataset,'R-04',rows).findings)==expect
@pytest.mark.parametrize('history,n,first_offset,span,expect',[(10,5,-7*DAY-HOUR,0,True),(12,6,-7*DAY-HOUR,10,True),(11,7,-7*DAY-HOUR,30,True),(15,5,-8*DAY,0,True),(12,8,-7*DAY-HOUR,100,True),(9,5,-7*DAY-HOUR,0,False),(10,4,-7*DAY-HOUR,0,False),(10,5,-7*DAY-HOUR+1,0,False),(10,5,-7*DAY-HOUR,2*HOUR,False),(0,5,-7*DAY-HOUR,0,False),(10,5,-8*DAY,0,True),(10,5,-8*DAY-1,0,False),(10,5,-7*DAY-HOUR,HOUR-1,True),(10,5,-7*DAY-HOUR,HOUR,False),(10,6,-7*DAY-HOUR,HOUR,True)])
def test_r05(dataset,history,n,first_offset,span,expect):
    # First observation plus history spaced across days; no baseline-hour coincidence.
    rows=([(first_offset,'A','B',100)]+[(-6*DAY+i*6000,'A','B',100) for i in range(history-1)] if history else [])+[(i*span//(n-1),'A','C',200) for i in range(n)]
    assert bool(one(dataset,'R-05',rows).findings)==expect
@pytest.mark.parametrize('n,span,delta,reverse,expect',[(2,1,0,False,True),(3,2,0,False,True),(4,3,0,False,True),(2,HOUR,0,False,True),(3,DAY,0,False,True),(1,0,0,False,False),(2,2*DAY+1,0,False,False),(2,0,1,False,False),(2,0,0,True,False),(2,0,-1,False,False),(2,2*DAY,0,False,True),(2,0,0,False,True),(3,2*DAY,0,False,True),(2,2*DAY-1,0,False,True),(2,2*DAY,1,False,False)])
def test_r07(dataset,n,span,delta,reverse,expect):
    rows=[(i*span//max(1,n-1),'B' if reverse and i else 'A','A' if reverse and i else 'B',10000+(delta if i else 0)) for i in range(n)]
    assert bool(one(dataset,'R-07',rows).findings)==expect

ROOT=Path(__file__).resolve().parents[1]
@pytest.mark.parametrize('name',['calibration_8001','calibration_8002','calibration_8003','legacy_FIN001'])
def test_exact_reference(name):
    p=ROOT/'evaluation/calibration_candidate1/datasets'/name/'transactions.csv';data=p.read_bytes(); a=analyze(load_csv(p),default_rules())
    assert a.status=='complete'
    assert {(f.rule_id,tuple(f.transaction_ids)) for r in a.rule_runs for f in r.findings}=={(f['rule_id'],tuple(f['transaction_ids'])) for f in evaluate(load_generated(data))}
@pytest.mark.parametrize('seed',range(8))
def test_random_reference(seed,dataset):
    rng=random.Random(seed); rows=[]
    for _ in range(100):
        a,b=rng.sample('ABCDE',2);rows.append((rng.randrange(500000),a,b,rng.choice([1000000,2000000,3000000,10000000])))
    d=dataset(rows);a=analyze(d,default_rules());assert a.status=='complete'
    assert {(f.rule_id,tuple(f.transaction_ids)) for r in a.rule_runs for f in r.findings}=={(f['rule_id'],tuple(f['transaction_ids'])) for f in evaluate(load_generated(make_csv(rows)))}

def test_dense_partial(dataset):
    rows=[(i,'A','B',2000000) for i in range(40)]+[(100+i,'B','C',2000000) for i in range(40)]+[(200+i,'C','A',2000000) for i in range(40)]
    a=analyze(dataset(rows),default_rules(),AnalysisBudget(per_rule_events=5));assert a.status=='partial';assert any(r.status=='partial' for r in a.rule_runs)

def test_cancel(dataset):
    e=Event();e.set()
    with pytest.raises(DomainError) as err:analyze(dataset([(0,'A','B',1)]),default_rules(),cancel=e)
    assert err.value.code=='CANCELLED'

def test_even_median_half_kopeck(dataset):
    rows=[(i,'A','B',m) for i,m in enumerate([2000000]*3+[2000001]*3)]+[(100,'A','C',10000003)]
    r=one(dataset,'R-01',rows);assert len(r.findings)==1
    a=analyze(dataset(rows),default_rules());f=next(f for f in a.facts if f.method=='history_median' and f.rule_id=='R-01')
    assert f.value.numerator==4000001 and f.value.denominator==2

def test_r02_overlapping_maximal(dataset):
    rows=[(t,'A','B',4000000) for t in (0,10,20,DAY+1)]
    r=one(dataset,'R-02',rows);assert {tuple(f.transaction_ids) for f in r.findings}=={('T0000','T0001','T0002'),('T0001','T0002','T0003')}

def test_r07_overlapping_maximal(dataset):
    rows=[(t,'A','B',10000) for t in (0,1,2*DAY+1)]
    r=one(dataset,'R-07',rows);assert {tuple(f.transaction_ids) for f in r.findings}=={('T0000','T0001'),('T0001','T0002')}

def test_historical_no_lookahead(dataset):
    rows=[(i,'A','B',1000000) for i in range(5)]+[(100,'A','C',10000000)]
    a=one(dataset,'R-01',rows);b=one(dataset,'R-01',rows+[(101,'A','D',1000000000)]);assert a.findings[0].transaction_ids==b.findings[0].transaction_ids

def test_datetime_extremes(dataset):
    rows=[('0001-01-01T00:00:00Z','A','B',1000000),('9999-12-31T23:59:59Z','B','C',1000000)]
    assert analyze(dataset(rows),default_rules()).status=='complete'
