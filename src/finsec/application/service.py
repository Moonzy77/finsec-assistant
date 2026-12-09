from __future__ import annotations
import logging
from contextlib import contextmanager
from datetime import datetime,timezone
from pathlib import Path
from threading import Lock
from time import monotonic
from importlib.resources import files
from uuid import uuid4
from pydantic import ValidationError
from finsec.domain.cases import Case,Selection,CaseViews,ViewFilters,Scope
from finsec.domain.conclusions import ConclusionState
from finsec.application.fingerprints import materials_digest
from finsec.llm.context import build, validate, CONTEXT_VERSION, PROMPT_VERSION
from finsec.domain.transactions import Dataset,GeneratorManifest
from finsec.domain.findings import AnalysisResult
from finsec.domain.errors import DomainError
from finsec.ingestion.csv_reader import load_csv,parse_csv,read_local,MAX_BYTES
from finsec.analysis.registry import default_rules,RULES
from finsec.analysis.engine import analyze
from finsec.analysis.budget import AnalysisBudget
from finsec.investigation.selection import propose_materials,confirm_materials
from finsec.investigation.views import build_views
from finsec.synthetic.generator import GeneratorSpec,generate
from finsec.persistence.case_json import save_case,open_case
from finsec.reports.html_report import export_html

def now(): return datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
class CaseService:
    """Single-case synchronous API. UI calls long operations from a worker."""
    def __init__(self, demo_path: str|Path|None=None, *, backend=None, conclusion_timeout=65):
        self._case:Case|None=None; self._lock=Lock();self._revision=0;self._notices=[]
        self._demo_path=Path(demo_path) if demo_path else None
        self._backend=backend
        if type(conclusion_timeout) not in (int,float) or not 0 < conclusion_timeout <= 600:
            raise ValueError("Некорректный таймаут заключения")
        self._conclusion_timeout=conclusion_timeout
    @contextmanager
    def _operation(self):
        if not self._lock.acquire(blocking=False): raise DomainError('STALE_RESULT','Другая операция уже выполняется')
        try: yield
        finally: self._lock.release()
    def _get(self):
        if self._case is None: raise DomainError('STALE_RESULT','Сначала откройте или создайте дело')
        return self._case
    @property
    def revision(self): return self._revision
    @property
    def open_notices(self): return tuple(self._notices)
    def snapshot(self)->Case:
        with self._operation(): return self._get().model_copy(deep=True)
    def _commit(self,case):
        self._case=case;self._revision+=1
        return case.model_copy(deep=True)
    def _update(self,**changes):
        return self._commit(self._get().model_copy(update={'updated_at':max(now(),self._get().updated_at),**changes}))
    def _invalidate(self,**changes):
        previous=self._get().conclusion
        return self._update(analysis=None,selection=None,conclusion=ConclusionState(status='stale' if previous.status!='not_requested' else 'not_requested'),**changes)
    def _new(self,case_id,title,description,dataset=None):
        stamp=now()
        try: return Case(case_id=case_id,title=title,description=description,created_at=stamp,updated_at=stamp,dataset=dataset,rules=list(default_rules()),conclusion=ConclusionState())
        except ValidationError: raise DomainError('BAD_FIELD','Некорректные поля карточки дела') from None
    def new_case(self,title:str,description:str='')->Case:
        with self._operation():
            c=self._new(str(uuid4()),title,description);self._notices=[];return self._commit(c)
    def open_demo(self)->Case:
        with self._operation():
            data=read_local(self._demo_path,MAX_BYTES) if self._demo_path else files('finsec').joinpath('resources/demo_FIN001.csv').read_bytes()
            dataset=parse_csv(data,source_kind='demo')
            c=self._new('FIN-001','Демонстрационное расследование','Демонстрационный набор операций.',dataset);self._notices=[];return self._commit(c)
    def import_csv(self,path:str|Path)->Dataset:
        with self._operation():
            self._get();dataset=load_csv(path);return self._invalidate(dataset=dataset).dataset
    def generate_dataset(self,spec:GeneratorSpec)->Dataset:
        with self._operation():
            self._get()
            try: result=generate(spec)
            except (TypeError,ValueError): raise DomainError('BAD_FIELD','Некорректные параметры генератора') from None
            manifest=GeneratorManifest(version=spec.generator_version,size=spec.size,seed=spec.seed,scenario_ids=list(spec.scenario_ids))
            dataset=parse_csv(result.csv_bytes,source_kind='synthetic',generator_manifest=manifest)
            return self._invalidate(dataset=dataset).dataset
    def set_enabled_rules(self,ids)->Case:
        with self._operation():
            c=self._get();ids=set(ids)
            if not ids or not ids<=set(RULES): raise DomainError('RULE_UNAVAILABLE','Выберите известные правила')
            rules=[r.model_copy(update={'enabled':r.rule_id in ids}) for r in c.rules]
            return self._invalidate(rules=rules) if rules!=c.rules else c.model_copy(deep=True)
    def run_analysis(self,budget:AnalysisBudget|None=None,cancel=None)->AnalysisResult:
        with self._operation():
            c=self._get()
            if not c.dataset: raise DomainError('EMPTY_DATASET','Нет операций для анализа')
            # Never keep an old result current after cancellation/failure.
            self._invalidate();a=analyze(c.dataset,tuple(c.rules),budget,cancel)
            return self._update(analysis=a).analysis
    def propose_materials(self,seed_ids=None)->Selection:
        with self._operation():
            c=self._get()
            if not c.analysis or not c.dataset: raise DomainError('STALE_RESULT','Сначала выполните анализ')
            s=propose_materials(c.analysis,seed_ids,c.dataset)
            conclusion=ConclusionState(status='stale' if c.conclusion.status!='not_requested' else 'not_requested')
            return self._update(selection=s,conclusion=conclusion).selection
    def confirm_materials(self,tx_ids)->Selection:
        with self._operation():
            c=self._get()
            if not c.analysis or not c.dataset or c.analysis.status=='error': raise DomainError('STALE_RESULT','Сначала выполните анализ')
            base=c.selection or propose_materials(c.analysis,[],c.dataset)
            s=confirm_materials(base,tx_ids,c.dataset)
            conclusion=ConclusionState(status='stale' if c.conclusion.status!='not_requested' else 'not_requested')
            return self._update(selection=s,conclusion=conclusion).selection
    def get_views(self,scope:Scope='dataset',filters:ViewFilters|None=None)->CaseViews:
        with self._operation(): return build_views(self._get(),scope,filters).model_copy(deep=True)
    def generate_conclusion(self,cancel=None)->ConclusionState:
        with self._operation():
            c=self._get()
            if not c.analysis or c.analysis.status=='error' or not c.selection or c.selection.status!='confirmed': raise DomainError('SELECTION_INVALID','Нужны актуальный анализ и подтверждённые материалы')
            if self._backend is None:
                return self._update(conclusion=ConclusionState(status='failed',error_code='MODEL_UNAVAILABLE')).conclusion
            try:
                evidence=build(c)
            except DomainError as exc:
                return self._update(conclusion=ConclusionState(status='failed',error_code=exc.code)).conclusion
            started=monotonic()
            outcomes=[]
            for attempt in range(2):
                try:
                    parsed=validate(self._backend.request(evidence, cancel=cancel, retry=bool(attempt), deadline=started+self._conclusion_timeout),evidence)
                    outcomes.append('accepted')
                    return self._update(conclusion=ConclusionState(
                        status='valid', payload=parsed, backend='llama.cpp-loopback',
                        materials_digest=materials_digest(c), context_digest=evidence.fingerprint,
                        context_version=CONTEXT_VERSION, prompt_version=PROMPT_VERSION, schema_version='1.0',
                        generated_at=now(), elapsed_ms=int((monotonic()-started)*1000),
                        attempt_count=len(outcomes), attempt_outcomes=outcomes)).conclusion
                except DomainError as exc:
                    outcomes.append(exc.code)
                    logging.getLogger(__name__).warning("LLM attempt %s: %s stage=%s elapsed=%.1fs", attempt+1, exc.code, exc.details_safe.get("stage", "-"), monotonic()-started)
                    if exc.code!='INVALID_RESPONSE' or attempt:
                        break
            return self._update(conclusion=ConclusionState(
                status='failed', error_code=outcomes[-1], attempt_count=len(outcomes),
                attempt_outcomes=outcomes, elapsed_ms=int((monotonic()-started)*1000))).conclusion
    def save_case(self,path:str|Path)->None:
        with self._operation(): save_case(self._get(),path)
    def open_case(self,path:str|Path)->Case:
        with self._operation():
            c,notices=open_case(path);self._notices=notices;return self._commit(c)
    def export_html(self,path:str|Path)->None:
        with self._operation(): export_html(self._get(),path)
