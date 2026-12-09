from fractions import Fraction
from finsec.analysis.index import EMPTY
from .common import Collector,amount,ratio,duration,text,count

def run(index,p,b,c):
    for x in index.sorted:
        b.charge(candidates=1)
        if x.m<p.min_minor: continue
        def visit(path,participants):
            last=path[-1]; s=index.outgoing.get(last.b,EMPTY); l,r=s.bounds(last.t,x.t+p.window_seconds,left_open=True)
            for i in range(l,r):
                b.charge(candidates=1); c.evaluated+=1; y=s.rows[i]
                if abs(y.m-x.m)*p.tolerance.denominator>x.m*p.tolerance.numerator: continue
                if y.b==x.a:
                    if len(path)+1 in (3,4):
                        event=(*path,y)
                        c.emit(event,[amount('first_amount',x.m,(x,)),* [amount('edge_amount_'+str(k+1),z.m,(z,)) for k,z in enumerate(event)],duration('cycle_span',y.t-x.t,event),count('cycle_length',len(event),event),ratio('max_relative_difference',max(Fraction(abs(z.m-x.m),x.m) for z in event),event),text('chronological_ids',' → '.join(z.id for z in event),event)])
                elif len(path)<3 and y.b not in participants:
                    visit((*path,y),participants|{y.b})
        visit((x,),{x.a,x.b})

def evaluate(index,spec,budget): return Collector(index,spec,budget).finish(run)
