from __future__ import annotations
from typing import Annotated, Literal
from pydantic import Field, field_validator, model_validator
from .types import Model, Id, Digest, Positive, utc, minor, safe_text, digest

class SourceRow(Model):
    record_no: Positive
    line_start: Positive
    line_end: Positive
    raw_timestamp: Annotated[str, Field(max_length=25)]
    raw_amount: Annotated[str, Field(max_length=15)]
    @model_validator(mode='after')
    def valid(self):
        if self.line_end<self.line_start: raise ValueError('Неверные строки источника')
        utc(self.raw_timestamp); minor(self.raw_amount)
        return self

class Transaction(Model):
    transaction_id: Id
    timestamp: str
    sender_id: Id
    receiver_id: Id
    amount_minor: Annotated[int,Field(gt=0,le=99999999999999)]
    currency: Literal['RUB']
    description: Annotated[str,Field(max_length=1024)] = ''
    sender_name: Annotated[str,Field(max_length=128)] = ''
    receiver_name: Annotated[str,Field(max_length=128)] = ''
    source: SourceRow
    @field_validator('description')
    @classmethod
    def desc(cls,s): return safe_text(s,True)
    @field_validator('sender_name','receiver_name')
    @classmethod
    def name(cls,s): return safe_text(s)
    @model_validator(mode='after')
    def valid(self):
        if self.sender_id==self.receiver_id: raise ValueError('Самоперевод')
        if utc(self.source.raw_timestamp)!=self.timestamp or minor(self.source.raw_amount)!=self.amount_minor: raise ValueError('Несогласованный источник')
        return self

class GeneratorManifest(Model):
    version: str
    seed: int
    size: Annotated[int, Field(ge=1,le=10000)]
    scenario_ids: list[str]

class Dataset(Model):
    source_kind: Literal['csv','synthetic','demo']
    source_sha256: Digest
    transactions: Annotated[list[Transaction], Field(min_length=1,max_length=10000)]
    dataset_digest: Digest
    generator_manifest: GeneratorManifest | None = None
    @model_validator(mode='after')
    def valid(self):
        if len({x.transaction_id for x in self.transactions})!=len(self.transactions): raise ValueError('Повтор ID')
        prev=1
        for i,x in enumerate(self.transactions,1):
            if x.source.record_no!=i or x.source.line_start!=prev+1: raise ValueError('Неверная последовательность источника')
            prev=x.source.line_end
        if self.generator_manifest and self.generator_manifest.size!=len(self.transactions): raise ValueError('Неверный размер генерации')
        if self.dataset_digest!=digest(self.model_dump(mode='json',exclude={'dataset_digest'})): raise ValueError('Неверный отпечаток набора')
        return self
    @classmethod
    def create(cls, *, source_kind, source_sha256, transactions, generator_manifest=None):
        payload=dict(source_kind=source_kind,source_sha256=source_sha256,transactions=[t.model_dump(mode='json') for t in transactions],generator_manifest=generator_manifest.model_dump(mode='json') if generator_manifest else None)
        return cls.model_validate({**payload,'dataset_digest':digest(payload)})
