from fractions import Fraction
from finsec.analysis.index import EMPTY
from .common import Collector,amount,ratio,duration,text

def run(index,p,b,c):
    for x in index.sorted:
        b.charge(candidates=1)
        if x.m<p.min_minor: continue
        s=index.outgoing.get(x.b,EMPTY); l,r=s.bounds(x.t,x.t+p.window_seconds,left_open=True)
        for i in range(l,r):
            b.charge(candidates=1); c.evaluated+=1; y=s.rows[i]
            if y.b==x.a or abs(y.m-x.m)*p.tolerance.denominator>x.m*p.tolerance.numerator: continue
            pair=(x,y)
            c.emit(pair,[amount('incoming_amount',x.m,(x,)),amount('outgoing_amount',y.m,(y,)),amount('absolute_difference',abs(y.m-x.m),pair),ratio('relative_difference',Fraction(abs(y.m-x.m),x.m),pair),duration('elapsed',y.t-x.t,pair),text('chronological_ids',' → '.join(z.id for z in pair),pair)])

def evaluate(index,spec,budget): return Collector(index,spec,budget).finish(run)
