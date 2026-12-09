from __future__ import annotations
import re
import hashlib
import json
from datetime import datetime, timezone
from fractions import Fraction
from typing import Annotated
from pydantic import BaseModel, ConfigDict, Field, model_validator

Id = Annotated[str, Field(pattern=r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$', min_length=1, max_length=64)]
Digest = Annotated[str, Field(pattern=r'^[0-9a-f]{64}$')]
Version = Annotated[str, Field(pattern=r'^[0-9]+\.[0-9]+\.[0-9]+$')]
NonNegative = Annotated[int, Field(ge=0)]
Positive = Annotated[int, Field(gt=0)]
class Model(BaseModel):
    model_config = ConfigDict(strict=True, extra='forbid', frozen=True, revalidate_instances='always', hide_input_in_errors=True)

class Ratio(Model):
    numerator: int
    denominator: Positive
    @model_validator(mode='after')
    def check_reduced(self):
        if Fraction(self.numerator,self.denominator).denominator != self.denominator:
            raise ValueError('Несокращённая дробь')
        return self
    @classmethod
    def of(cls, x: Fraction | int):
        f=Fraction(x)
        return cls(numerator=f.numerator, denominator=f.denominator)

def canonical(obj) -> bytes:
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

def digest(obj) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()

TIME = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])\Z')
AMOUNT = re.compile(r'[0-9]{1,12}(?:\.[0-9]{1,2})?\Z')
EPOCH=datetime(1970,1,1,tzinfo=timezone.utc)

def utc(raw: str) -> str:
    if not TIME.fullmatch(raw): raise ValueError('Неверный формат даты')
    try: return datetime.fromisoformat(raw.replace('Z','+00:00')).astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00','Z')
    except (ValueError, OverflowError): raise ValueError('Некорректная дата или зона') from None

def seconds(value: str) -> int:
    d=datetime.fromisoformat(value.replace('Z','+00:00'))-EPOCH
    return d.days*86400+d.seconds

def minor(raw: str) -> int:
    if not AMOUNT.fullmatch(raw): raise ValueError('Неверный формат суммы')
    a,_,b=raw.partition('.')
    n=int(a)*100+int(b.ljust(2,'0'))
    if not 0<n<=99999999999999: raise ValueError('Сумма вне диапазона')
    return n

def safe_text(s: str, multiline: bool=False) -> str:
    for c in s:
        n=ord(c)
        if (n<32 or 127<=n<=159) and not (multiline and c in '\r\n\t') or 0x202a<=n<=0x202e or 0x2066<=n<=0x2069 or 0xd800<=n<=0xdfff:
            raise ValueError('Недопустимый символ')
    return s

def money(n: int) -> str:
    return f'{n//100}.{n%100:02d}'
