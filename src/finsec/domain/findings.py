from __future__ import annotations
from typing import Literal, Annotated
from pydantic import Field, model_validator
from .types import Model, Id, Digest, Version, Ratio, NonNegative, Positive

RuleId=Literal['R-01','R-02','R-03','R-04','R-05','R-07']
Priority=Literal['low','medium','high']
class R01Params(Model):
    history_seconds: Positive=2592000
    min_history: Positive=5
    multiplier: Positive=5
    min_minor: Positive=10000000
class R02Params(Model):
    window_seconds: Positive=86400
    min_count: Positive=3
    individual_lt_minor: Positive=10000000
    total_min_minor: Positive=10000000
class R03Params(Model):
    window_seconds: Positive=86400
    min_minor: Positive=1000000
    tolerance: Ratio=Ratio(numerator=1,denominator=10)
class R04Params(Model):
    window_seconds: Positive=259200
    min_minor: Positive=1000000
    tolerance: Ratio=Ratio(numerator=1,denominator=5)
class R05Params(Model):
    window_seconds: Positive=3600
    baseline_days: Positive=7
    history_seconds: Positive=691200
    min_history: Positive=10
    min_count: Positive=5
    multiplier: Positive=3
class R07Params(Model):
    window_seconds: Positive=172800
    min_count: Positive=2
RuleParams=R01Params|R02Params|R03Params|R04Params|R05Params|R07Params
PARAM_TYPES={'R-01':R01Params,'R-02':R02Params,'R-03':R03Params,'R-04':R04Params,'R-05':R05Params,'R-07':R07Params}
class RuleSpec(Model):
    rule_id: RuleId
    version: Version='1.0.0'
    enabled: bool=True
    parameters: RuleParams
    @model_validator(mode='before')
    @classmethod
    def select_params(cls, data):
        if isinstance(data,dict) and isinstance(data.get('parameters'),dict) and data.get('rule_id') in PARAM_TYPES:
            data={**data,'parameters':PARAM_TYPES[data['rule_id']].model_validate(data['parameters'])}
        return data
    @model_validator(mode='after')
    def valid(self):
        if type(self.parameters) is not PARAM_TYPES[self.rule_id]: raise ValueError('Параметры не соответствуют правилу')
        return self
class Limitation(Model):
    code: str
    message: str
class Fact(Model):
    fact_id: str
    kind: Literal['amount_minor','count','duration_seconds','ratio','utc','text']
    value: int|Ratio|str
    unit: str
    scope: Literal['dataset','selection','finding']
    source_tx_ids: list[Id]
    rule_id: RuleId|None=None
    method: str
    @model_validator(mode='after')
    def valid(self):
        if self.kind in ('count','duration_seconds') and (type(self.value) is not int or self.value<0): raise ValueError('Неверный счётчик')
        if self.kind=='amount_minor' and type(self.value) is not int and not isinstance(self.value,Ratio): raise ValueError('Неверная сумма')
        if self.kind=='ratio' and not isinstance(self.value,Ratio): raise ValueError('Неверная дробь')
        if self.kind in ('utc','text') and not isinstance(self.value,str): raise ValueError('Неверный текст')
        if not self.source_tx_ids or len(set(self.source_tx_ids))!=len(self.source_tx_ids): raise ValueError('Некорректные ссылки факта')
        return self
class Finding(Model):
    finding_id: str
    rule_id: RuleId
    rule_version: Version
    transaction_ids: Annotated[list[Id],Field(min_length=1,max_length=10000)]
    participant_ids: list[Id]
    fact_ids: list[str]
    parameters: RuleParams
    reason_code: str
    priority: Priority
    priority_reason: str
    @model_validator(mode='before')
    @classmethod
    def select_params(cls,data):
        if isinstance(data,dict) and isinstance(data.get('parameters'),dict) and data.get('rule_id') in PARAM_TYPES:
            data={**data,'parameters':PARAM_TYPES[data['rule_id']].model_validate(data['parameters'])}
        return data
    @model_validator(mode='after')
    def valid(self):
        if self.transaction_ids!=sorted(set(self.transaction_ids)): raise ValueError('Неканонические ID события')
        if self.participant_ids!=sorted(set(self.participant_ids)) or len(set(self.fact_ids))!=len(self.fact_ids): raise ValueError('Повторы ссылок')
        if type(self.parameters) is not PARAM_TYPES[self.rule_id]: raise ValueError('Параметры не соответствуют правилу')
        return self
class RuleRun(Model):
    rule_id: RuleId
    version: Version
    status: Literal['disabled','complete','partial','error']
    evaluated_count: NonNegative
    insufficient_history_count: NonNegative
    insufficient_tx_ids: list[Id]
    limitations: list[Limitation]
    findings: list[Finding]
    diagnostics: dict[str,NonNegative]
class AnalysisSummary(Model):
    transaction_count: NonNegative
    total_minor: NonNegative
    finding_count: NonNegative
    flagged_transaction_count: NonNegative
    flagged_minor: NonNegative
class AnalysisResult(Model):
    analysis_digest: Digest
    engine_version: Version
    dataset_digest: Digest
    rule_runs: list[RuleRun]
    facts: list[Fact]
    summary: AnalysisSummary
    status: Literal['complete','partial','error']
    limitations: list[Limitation]
