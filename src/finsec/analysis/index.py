from __future__ import annotations
from collections import defaultdict
from bisect import bisect_left,bisect_right
from dataclasses import dataclass
from finsec.domain.transactions import Dataset, Transaction
from finsec.domain.types import seconds
@dataclass(frozen=True,slots=True)
class Entry:
    tx: Transaction
    t: int
    @property
    def id(self): return self.tx.transaction_id
    @property
    def a(self): return self.tx.sender_id
    @property
    def b(self): return self.tx.receiver_id
    @property
    def m(self): return self.tx.amount_minor
@dataclass(frozen=True,slots=True)
class Series:
    rows: tuple[Entry,...]
    times: tuple[int,...]
    @classmethod
    def of(cls,rows): return cls(tuple(rows),tuple(x.t for x in rows))
    def bounds(self,start,end,*,left_open=False,right_open=False):
        return ((bisect_right if left_open else bisect_left)(self.times,start),(bisect_left if right_open else bisect_right)(self.times,end))
EMPTY=Series((),())
class TxIndex:
    def __init__(self,dataset:Dataset):
        self.dataset=dataset
        self.sorted=tuple(sorted((Entry(x,seconds(x.timestamp)) for x in dataset.transactions),key=lambda x:(x.t,x.id)))
        self.by_id={x.id:x for x in self.sorted}
        outgoing=defaultdict(list); incoming=defaultdict(list); pair=defaultdict(list); amount_pair=defaultdict(list)
        for x in self.sorted:
            outgoing[x.a].append(x); incoming[x.b].append(x); pair[x.a,x.b].append(x); amount_pair[x.a,x.b,x.m].append(x)
        for name,value in [('outgoing',outgoing),('incoming',incoming),('pair',pair),('amount_pair',amount_pair)]: setattr(self,name,{k:Series.of(v) for k,v in sorted(value.items())})
