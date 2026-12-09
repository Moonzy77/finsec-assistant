from itertools import accumulate
from finsec.analysis.index import Series
from finsec.analysis.statistics import maximal_windows
from .common import Collector,amount,count,duration

def run(index,p,b,c):
    for source in index.pair.values():
        group=Series.of([x for x in source.rows if x.m<p.individual_lt_minor]); rows=group.rows
        sums=list(accumulate((x.m for x in rows),initial=0))
        for l,r in maximal_windows(group,p.window_seconds):
            b.charge(candidates=1); c.evaluated+=1
            if r-l<p.min_count or sums[r]-sums[l]<p.total_min_minor: continue
            b.check(links=6*(r-l)); event=rows[l:r]
            c.emit(event,[count('window_count',r-l,event),amount('window_sum',sums[r]-sums[l],event),amount('maximum_amount',max(x.m for x in event),event),duration('window_span',event[-1].t-event[0].t,event),amount('total_threshold',p.total_min_minor,event)])

def evaluate(index,spec,budget): return Collector(index,spec,budget).finish(run)
