from dataclasses import dataclass
from time import monotonic
from finsec.domain.errors import DomainError
class LimitReached(Exception): pass
@dataclass(frozen=True,slots=True)
class AnalysisBudget:
    max_candidates: int=2_000_000
    max_events: int=3000
    max_links: int=120_000
    per_rule_candidates: int=600_000
    per_rule_events: int=1000
    per_rule_links: int=60_000
    timeout_s: float=30.0
    def __post_init__(self):
        for key, ceiling in (('max_candidates',2_000_000),('max_events',3000),('max_links',120_000),('per_rule_candidates',600_000),('per_rule_events',1000),('per_rule_links',60_000)):
            if type(getattr(self,key)) is not int or not 1<=getattr(self,key)<=ceiling: raise ValueError('Некорректный лимит')
        if not 0<self.timeout_s<=300: raise ValueError('Некорректный таймаут')
class Tracker:
    def __init__(self, budget, cancel):
        self.budget=budget; self.cancel=cancel; self.deadline=monotonic()+budget.timeout_s
        self.total=[0,0,0]
    def rule(self): return RuleBudget(self)
class RuleBudget:
    def __init__(self, tracker): self.tracker=tracker; self.count=[0,0,0]
    def check(self,candidates=0,events=0,links=0):
        t=self.tracker; b=t.budget
        if t.cancel is not None and t.cancel.is_set(): raise DomainError('CANCELLED','Анализ отменён')
        if monotonic()>t.deadline: raise LimitReached('TIME_LIMIT')
        for i,(inc,limit,sub) in enumerate(zip((candidates,events,links),(b.max_candidates,b.max_events,b.max_links),(b.per_rule_candidates,b.per_rule_events,b.per_rule_links))):
            if t.total[i]+inc>limit or self.count[i]+inc>sub: raise LimitReached(('CANDIDATE_LIMIT','EVENT_LIMIT','LINK_LIMIT')[i])
    def charge(self,candidates=0,events=0,links=0):
        self.check(candidates,events,links)
        for i,inc in enumerate((candidates,events,links)): self.tracker.total[i]+=inc; self.count[i]+=inc
    def diagnostics(self): return dict(zip(('candidates','events','links'),self.count))
