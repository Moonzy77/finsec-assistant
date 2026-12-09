from fractions import Fraction
from bisect import bisect_right
from finsec.analysis.statistics import median_sorted,add_sorted,remove_sorted
from .common import Collector,amount,count,ratio,duration

def run(index,p,b,c):
    for series in index.outgoing.values():
        rows=series.rows; values=[]; l=i=0
        while i<len(rows):
            t=rows[i].t; j=bisect_right(series.times,t,i)
            while l<i and rows[l].t<t-p.history_seconds:
                remove_sorted(values,rows[l].m); l+=1
            for x in rows[i:j]:
                b.charge(candidates=1); c.evaluated+=1
                if len(values)<p.min_history: c.insufficient.add(x.id); continue
                m=median_sorted(values)
                if x.m>=p.min_minor and x.m>=p.multiplier*m:
                    # Preflight before materializing long historical references.
                    b.check(links=4+3*len(values))
                    h=rows[l:i]
                    c.emit((x,),[amount('current_amount',x.m,(x,)),amount('history_median',m,h),count('history_count',len(h),h),ratio('current_to_median',Fraction(x.m,m),(x,*h)),duration('history_window',p.history_seconds,(x,))])
            for x in rows[i:j]: add_sorted(values,x.m)
            i=j

def evaluate(index,spec,budget): return Collector(index,spec,budget).finish(run)
