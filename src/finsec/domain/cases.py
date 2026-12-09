from __future__ import annotations
from typing import Literal,Annotated
from pydantic import Field,field_validator,model_validator
from .types import Model,Id,Digest,NonNegative,utc,safe_text
from .transactions import Dataset,Transaction
from .findings import RuleSpec,AnalysisResult,Priority,Finding
from .conclusions import ConclusionState

Scope=Literal['dataset','selection']
class Selection(Model):
    seed_finding_ids: list[str]
    proposed_tx_ids: list[Id]
    confirmed_tx_ids: list[Id]
    status: Literal['proposed','confirmed']
    basis_analysis_digest: Digest
    @model_validator(mode='after')
    def valid(self):
        for v in (self.seed_finding_ids,self.proposed_tx_ids,self.confirmed_tx_ids):
            if v!=sorted(set(v)): raise ValueError('Неканонические ID материалов')
        if (self.status=='confirmed')!=bool(self.confirmed_tx_ids): raise ValueError('Некорректное подтверждение')
        return self
class GraphNode(Model):
    participant_id: Id
    display_name: str
    in_count: NonNegative
    out_count: NonNegative
    in_minor: NonNegative
    out_minor: NonNegative
class GraphEdge(Model):
    sender_id: Id
    receiver_id: Id
    tx_ids: list[Id]
    count: NonNegative
    total_minor: NonNegative
    finding_ids: list[str]
    priority: Priority|None=None
class GraphData(Model):
    scope: Scope
    nodes: list[GraphNode]
    edges: list[GraphEdge]
class ParticipantCard(Model):
    participant_id: Id
    name_variants: list[str]
    scope: Scope
    in_count: NonNegative
    out_count: NonNegative
    in_minor: NonNegative
    out_minor: NonNegative
    counterparties: list[Id]
    transaction_ids: list[Id]
    finding_ids: list[str]
class ViewFilters(Model):
    participant_id: Id|None=None
    transaction_ids: list[Id]|None=None
class CaseViews(Model):
    scope: Scope
    scope_transaction_count: NonNegative
    visible_transaction_count: NonNegative
    graph: GraphData
    participants: list[ParticipantCard]
    timeline: list[Transaction]
    full_findings: list[Finding]
    partial_findings: list[Finding]
class Case(Model):
    case_id: Id
    title: Annotated[str,Field(min_length=1,max_length=160)]
    description: Annotated[str,Field(max_length=2000)]
    created_at: str
    updated_at: str
    dataset: Dataset|None=None
    rules: list[RuleSpec]
    analysis: AnalysisResult|None=None
    selection: Selection|None=None
    conclusion: ConclusionState
    @field_validator('title','description')
    @classmethod
    def texts(cls,s): return safe_text(s,True)
    @field_validator('created_at','updated_at')
    @classmethod
    def timestamps(cls,s):
        if utc(s)!=s: raise ValueError('Ожидается UTC')
        return s
    @model_validator(mode='after')
    def valid(self):
        if self.updated_at<self.created_at: raise ValueError('Некорректная дата дела')
        if self.analysis and (not self.dataset or self.analysis.dataset_digest!=self.dataset.dataset_digest): raise ValueError('Неактуальный анализ')
        if self.selection:
            if not self.analysis or self.selection.basis_analysis_digest!=self.analysis.analysis_digest: raise ValueError('Неактуальные материалы')
            ids={x.transaction_id for x in self.dataset.transactions}
            if not set(self.selection.proposed_tx_ids+self.selection.confirmed_tx_ids)<=ids: raise ValueError('Неизвестные операции')
            fs={f.finding_id for r in self.analysis.rule_runs for f in r.findings}
            if not set(self.selection.seed_finding_ids)<=fs: raise ValueError('Неизвестный признак')
        return self
