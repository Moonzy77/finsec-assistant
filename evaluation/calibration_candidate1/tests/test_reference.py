import random
from dataclasses import replace
import pytest
from calibration_workbench.reference import Tx,evaluate,DAY,HOUR,load_generated
from calibration_workbench.generator import generate,GeneratorSpec


def x(i,t,a,b,m): return Tx(str(i),t,a,b,m)
def events(rows,rule): return {tuple(e['transaction_ids']) for e in evaluate(rows) if e['rule_id']==rule}

@pytest.mark.parametrize('m,expected',[(10_000_000,True),(9_999_999,False),(10_000_001,True)])
def test_large(m,expected):
    rows=[x(i,i*DAY,'A','B',2_000_000) for i in range(5)]+[x(9,6*DAY,'A','C',m)]
    assert (('9',) in events(rows,'R-01'))==expected


def test_large_history_strict_time():
    rows=[x(i,i*DAY,'A','B',2_000_000) for i in range(4)]+[x(8,6*DAY,'A','B',1),x(9,6*DAY,'A','C',20_000_000)]
    assert not events(rows,'R-01')
    assert not events(rows+[x(10,7*DAY,'A','D',1)],'R-01') & {('9',)}

@pytest.mark.parametrize('delta,expected',[(DAY,True),(DAY+1,False)])
def test_split(delta,expected):
    rows=[x(1,0,'A','B',3_000_000),x(2,1,'A','B',3_000_000),x(3,delta,'A','B',4_000_000)]
    assert (('1','2','3') in events(rows,'R-02'))==expected


def test_split_overlaps_not_merged():
    rows=[x(i+1,i*DAY//2,'A','B',4_000_000) for i in range(4)]
    assert events(rows,'R-02')=={('1','2','3'),('2','3','4')}

@pytest.mark.parametrize('delta,m,b,expected',[(DAY,1_100_000,'C',True),(1,900_000,'C',True),(0,1_000_000,'C',False),(DAY+1,1_000_000,'C',False),(1,1_100_001,'C',False),(1,1_000_000,'A',False)])
def test_transit(delta,m,b,expected):
    assert bool(events([x(1,0,'A','B',1_000_000),x(2,delta,'B',b,m)],'R-03'))==expected

@pytest.mark.parametrize('actors,ts,expected',[(('A','B','C','A'),(0,1,3*DAY),True),(('A','B','C','A'),(0,1,3*DAY+1),False),(('A','B','C','A'),(0,0,3),False),(('A','B','A'),(0,1),False),(('A','B','C','D','A'),(0,1,2,3),True),(('A','B','C','D','E','A'),(0,1,2,3,4),False)])
def test_cycles(actors,ts,expected):
    rows=[x(i,t,a,b,1_000_000) for i,(t,a,b) in enumerate(zip(ts,actors,actors[1:]))]
    assert bool(events(rows,'R-04'))==expected


def test_cycle_amount_boundary():
    rows=[x(1,0,'A','B',1_000_000),x(2,1,'B','C',800_000),x(3,2,'C','A',1_200_000)]
    assert events(rows,'R-04')=={('1','2','3')}
    assert not events(rows[:2]+[replace(rows[2],m=1_200_001)],'R-04')


def freq_history(t):
    return [x(f'h{i}',t-8*DAY+i*HOUR,'A','B',1_000) for i in range(10)]

@pytest.mark.parametrize('count,expected',[(4,False),(5,True),(6,True)])
def test_frequency(count,expected):
    t=10*DAY; rows=freq_history(t)+[x(f'x{i}',t,'A','B',1000) for i in range(count)]
    assert bool(events(rows,'R-05'))==expected


def test_frequency_history_insufficient_and_open_left():
    t=10*DAY; burst=[x(f'x{i}',t,'A','B',1000) for i in range(4)]
    assert not events(freq_history(t)+burst+[x('edge',t-HOUR,'A','B',1000)],'R-05')
    assert not events(burst+[x('same',t,'A','B',1000)],'R-05')

@pytest.mark.parametrize('delta,m,b,expected',[(2*DAY,1000,'B',True),(2*DAY+1,1000,'B',False),(0,1000,'B',True),(0,1001,'B',False),(0,1000,'C',False)])
def test_repeat(delta,m,b,expected):
    assert bool(events([x(1,0,'A','B',1000),x(2,delta,'A',b,m)],'R-07'))==expected


def test_permutation_and_shift_invariance():
    rows=load_generated(generate(GeneratorSpec(1000,8001)).csv_bytes); baseline=evaluate(rows)
    random.Random(42).shuffle(rows)
    assert evaluate(rows)==baseline
    assert evaluate([replace(x,t=x.t+100*DAY,a='Z'+x.a,b='Z'+x.b) for x in rows])==baseline


def test_dense_limit_explicit():
    rows=[x(i,i,'A','B',1_000_000) for i in range(100)]
    with pytest.raises(RuntimeError,match='work limit'): evaluate(rows,max_work=10)
