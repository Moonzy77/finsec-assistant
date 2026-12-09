from finsec.analysis.statistics import maximal_windows
from .common import Collector,amount,count,duration

def run(index,p,b,c):
    for s in index.amount_pair.values():
        for l,r in maximal_windows(s,p.window_seconds):
            b.charge(candidates=1); c.evaluated+=1
            if r-l<p.min_count: continue
            b.check(links=5*(r-l)); event=s.rows[l:r]
            c.emit(event,[amount('single_amount',event[0].m,event),count('window_count',r-l,event),amount('window_sum',event[0].m*(r-l),event),duration('window_span',event[-1].t-event[0].t,event)])

def evaluate(index,spec,budget): return Collector(index,spec,budget).finish(run)
