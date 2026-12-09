from bisect import bisect_right
from finsec.analysis.statistics import median_sorted
from .common import Collector,count,duration,ratio
from fractions import Fraction

def run(index,p,b,c):
    for s in index.outgoing.values():
        rows=s.rows; times=s.times; i=0; pending=None
        # Right ends strictly grow, left bounds never decrease. Keep only the
        # last triggered window for each identical left bound; no quadratic subsets.
        def emit(w):
            l,r,hlo,hhi,base_bounds,counts,m=w
            b.check(links=(r-l)*4+2*(hhi-hlo)+sum(hi-lo or hhi-hlo for lo,hi in base_bounds))
            event=rows[l:r]; hist=rows[hlo:hhi]; values=[count('current_count',r-l,event),count('history_count',hhi-hlo,hist),ratio('baseline_median',m,hist),duration('window_seconds',p.window_seconds,event),ratio('current_to_baseline',Fraction(r-l,max(1,m)),event)]
            for d,((lo,hi),n) in enumerate(zip(base_bounds,counts),1):
                values.append(count(f'baseline_day_{d}',n,rows[lo:hi] or hist))
            c.emit(event,values)
        while i<len(rows):
            t=times[i]; r=bisect_right(times,t,i); b.charge(candidates=1); c.evaluated+=r-i
            l,_=s.bounds(t-p.window_seconds,t,left_open=True)
            hlo,hhi=s.bounds(t-p.history_seconds,t-p.window_seconds)
            if times[0]>t-p.baseline_days*86400-p.window_seconds or hhi-hlo<p.min_history:
                c.insufficient.update(x.id for x in rows[i:r]); i=r; continue
            if r-l>=p.min_count:
                bounds=[s.bounds(t-d*86400-p.window_seconds,t-d*86400,left_open=True) for d in range(1,p.baseline_days+1)]
                counts=[hi-lo for lo,hi in bounds]; m=median_sorted(sorted(counts))
                if r-l>=p.multiplier*max(1,m):
                    if pending is not None and pending[0]!=l: emit(pending)
                    pending=(l,r,hlo,hhi,bounds,counts,m)
            i=r
        if pending is not None: emit(pending)

def evaluate(index,spec,budget): return Collector(index,spec,budget).finish(run)
