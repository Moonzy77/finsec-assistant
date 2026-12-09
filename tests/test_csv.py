from pathlib import Path
import pytest
from pydantic import ValidationError
from finsec.ingestion.csv_reader import parse_csv,load_csv
from finsec.domain.errors import DomainError
from finsec.domain.transactions import Dataset,Transaction
from finsec.domain.types import utc,minor,Ratio
from conftest import make_csv

@pytest.mark.parametrize('raw,expected',[('0.01',1),('1',100),('01.2',120),('999999999999.99',99999999999999),('000000000001',100)])
def test_money(raw,expected):assert minor(raw)==expected
@pytest.mark.parametrize('bad',['0','0.00','-1','1.001','1e3','1,2',' 1','1 ','+1','NaN','١','1000000000000','1.','1\n'])
def test_money_invalid(bad):
    with pytest.raises(ValueError):minor(bad)
@pytest.mark.parametrize('raw,expected',[('2026-01-01T10:00:00+03:00','2026-01-01T07:00:00Z'),('2026-01-01T00:00:00-03:30','2026-01-01T03:30:00Z'),('0001-01-01T00:00:00Z','0001-01-01T00:00:00Z'),('9999-12-31T23:59:59Z','9999-12-31T23:59:59Z')])
def test_utc(raw,expected):assert utc(raw)==expected
@pytest.mark.parametrize('bad',['2026-01-01T00:00:00','2026-01-01 00:00:00Z','2026-01-01T00:00:60Z','2026-01-01T00:00:00.1Z','2026-02-29T00:00:00Z','2026-01-01T00:00:00+24:00','2026-01-01T00:00:00+00:60','0001-01-01T00:00:00+01:00','9999-12-31T23:59:59-01:00'])
def test_bad_utc(bad):
    with pytest.raises(ValueError):utc(bad)
BASE=make_csv([(0,'A','B',100)])
@pytest.mark.parametrize('data,code',[(b'','EMPTY_DATASET'),(BASE.splitlines()[0]+b'\n','EMPTY_DATASET'),(b'\xff','BAD_ENCODING'),(BASE.replace(b'currency',b'unknown'),'BAD_HEADER'),(BASE.replace(b'currency',b'amount'),'BAD_HEADER'),(BASE+b'\n','BAD_CSV'),(BASE.replace(b'RUB',b'USD'),'UNSUPPORTED_CURRENCY'),(BASE.replace(b',A,B,',b',A,A,'),'SELF_TRANSFER'),(BASE+BASE.splitlines()[1]+b'\n','DUPLICATE_ID'),(BASE.replace(b'T0000',b' T0000'),'BAD_FIELD'),(BASE.replace(b'T0000',b'T0000\x00'),'BAD_FIELD'),(BASE.replace(b',A,B,',b',A,B,extra,'),'BAD_CSV'),(BASE.replace(b'RUB,',b'RUB,"abc'),'BAD_CSV'),(BASE.replace(b'RUB,',b'RUB,a"b'),'BAD_CSV'),(BASE.replace(b'RUB,',b'RUB,"x"y'),'BAD_CSV'),(BASE.replace(b'RUB,',b'RUB,\x00'),'BAD_FIELD'),(BASE.replace(b'RUB,',b'RUB,'+'\u202e'.encode()),'BAD_FIELD'),(BASE.replace(b'RUB,',b'RUB,'+b'a'*1025),'BAD_FIELD'),(BASE.replace(b'1.00',b'1.000'),'BAD_FIELD')])
def test_invalid_csv(data,code):
    with pytest.raises(DomainError) as e:parse_csv(data)
    assert e.value.code==code

def test_bom_multiline():
    d=parse_csv(b'\xef\xbb\xbf'+make_csv([(0,'A','B',100,'a\n"b"'),(1,'A','B',101)]));assert d.transactions[0].description=='a\n"b"';assert d.transactions[0].source.line_end==3;assert d.transactions[1].source.line_start==4
@pytest.mark.parametrize('n',[1,100,10000])
def test_rows(n): assert len(parse_csv(make_csv([(i,'A','B',1) for i in range(n)])).transactions)==n

def test_row_overflow():
    with pytest.raises(DomainError,match='10 000'):parse_csv(make_csv([(i,'A','B',1) for i in range(10001)]))

def test_byte_overflow(tmp_path):
    p=tmp_path/'oversize';p.write_bytes(b'x'*5000001)
    with pytest.raises(DomainError) as e:load_csv(p)
    assert e.value.code=='FILE_TOO_LARGE'

def test_digest_tamper():
    d=parse_csv(BASE).model_dump();d['transactions'][0]['amount_minor']=999
    with pytest.raises(ValidationError):Dataset.model_validate(d)

def test_strict_types():
    d=parse_csv(BASE).transactions[0].model_dump();d['amount_minor']=True
    with pytest.raises(ValidationError):Transaction.model_validate(d)

def test_ratio():
    with pytest.raises(ValidationError):Ratio(numerator=2,denominator=4)

def test_nonregular(tmp_path):
    with pytest.raises(DomainError):load_csv(tmp_path)

def test_exact_byte_limit():
    n=10000; base=make_csv([(i,'A','B',1) for i in range(n)]);extra=5_000_000-len(base);q,r=divmod(extra,n)
    data=make_csv([(i,'A','B',1,'x'*(q+(i<r))) for i in range(n)])
    assert len(data)==5_000_000
    assert len(parse_csv(data).transactions)==n
    with pytest.raises(DomainError) as e:parse_csv(data+b'x')
    assert e.value.code=='FILE_TOO_LARGE'
