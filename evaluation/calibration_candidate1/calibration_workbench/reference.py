"""Independent, deliberately simple §6 reference for small calibration data.
Independent reference implementation; not the production engine.
"""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
from statistics import median

RULES=('R-01','R-02','R-03','R-04','R-05','R-07')
DAY=86400
HOUR=3600
EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)

@dataclass(frozen=True, slots=True)
class Tx:
    id: str
    t: int
    a: str
    b: str
    m: int


def load_generated(data: bytes) -> list[Tx]:
    """For our own generated calibration CSV only; not a replacement for strict importer."""
    if len(data)>5_000_000: raise ValueError('file limit')
    rows=[]
    for r in csv.DictReader(io.StringIO(data.decode('utf-8-sig'))):
        x=datetime.fromisoformat(r['timestamp'].replace('Z','+00:00'))-EPOCH
        a,_,b=r['amount'].partition('.')
        rows.append(Tx(r['transaction_id'],x.days*DAY+x.seconds,r['sender_id'],r['receiver_id'],int(a)*100+int(b.ljust(2,'0') or '0')))
    if not 1<=len(rows)<=10000 or len({x.id for x in rows})!=len(rows): raise ValueError('invalid calibration data')
    return rows


def _maximal(windows: set[frozenset[str]]) -> set[frozenset[str]]:
    kept=[]
    for group in sorted(windows,key=lambda s:(-len(s),sorted(s))):
        if not any(group<=other for other in kept): kept.append(group)
    return set(kept)


def _windows(group: list[Tx], duration: int):
    # Definition-first exhaustive construction (small calibration oracle).
    raw={frozenset(x.id for x in group if t<=x.t<=t+duration) for t in {x.t for x in group}}
    return _maximal(raw)


def evaluate(rows: list[Tx], *, max_work: int=2_000_000) -> list[dict]:
    """Return exact event sets. Raise, rather than silently truncate, on work limit."""
    if len(rows)>3500: raise ValueError('reference limited to 3500 operations')
    if max_work<1: raise ValueError('invalid work limit')
    by_id={x.id:x for x in rows}
    if len(by_id)!=len(rows): raise ValueError('duplicate transaction')
    out=defaultdict(list); pairs=defaultdict(list); amounts=defaultdict(list)
    for x in sorted(rows,key=lambda x:(x.t,x.id)):
        out[x.a].append(x); pairs[x.a,x.b].append(x); amounts[x.a,x.b,x.m].append(x)
    found={rule:set() for rule in RULES}
    work=0
    def tick(n=1):
        nonlocal work
        work+=n
        if work>max_work: raise RuntimeError('reference work limit; no complete result')
    for group in out.values():
        tick(len(group)**2*2)
        for x in group:
            h=[Fraction(y.m) for y in group if x.t-30*DAY<=y.t<x.t]
            if len(h)>=5 and x.m>=10_000_000 and x.m>=5*median(h):
                found['R-01'].add(frozenset((x.id,)))
        f=set()
        for t in {x.t for x in group}:
            if group[0].t>t-7*DAY-HOUR: continue
            if sum(t-8*DAY<=x.t<=t-HOUR for x in group)<10: continue
            current=[x.id for x in group if t-HOUR<x.t<=t]
            base=[sum(t-d*DAY-HOUR<x.t<=t-d*DAY for x in group) for d in range(1,8)]
            if len(current)>=5 and len(current)>=3*max(1,median(base)):
                f.add(frozenset(current))
        found['R-05'].update(_maximal(f))
    for group in pairs.values():
        eligible=[x for x in group if x.m<10_000_000]
        tick(len(eligible)**2)
        for g in _windows(eligible,DAY):
            if len(g)>=3 and sum(by_id[i].m for i in g)>=10_000_000: found['R-02'].add(g)
    for group in amounts.values():
        tick(len(group)**2)
        found['R-07'].update(g for g in _windows(group,2*DAY) if len(g)>=2)
    for x in rows:
        if x.m<1_000_000: continue
        for y in out[x.b]:
            tick()
            if y.b!=x.a and 0<y.t-x.t<=DAY and abs(y.m-x.m)*10<=x.m:
                found['R-03'].add(frozenset((x.id,y.id)))
        def visit(path: tuple[Tx,...], participants: frozenset[str]):
            last=path[-1]
            for nxt in out[last.b]:
                tick()
                if not last.t<nxt.t<=x.t+3*DAY or abs(nxt.m-x.m)*5>x.m: continue
                if nxt.b==x.a:
                    if len(path)+1 in (3,4): found['R-04'].add(frozenset(z.id for z in (*path,nxt)))
                elif len(path)<3 and nxt.b not in participants:
                    visit((*path,nxt),participants|{nxt.b})
        visit((x,),frozenset((x.a,x.b)))
    return [{'rule_id':rule,'transaction_ids':sorted(g)} for rule in RULES for g in sorted(found[rule],key=lambda s:sorted(s))]
