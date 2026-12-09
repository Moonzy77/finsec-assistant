from __future__ import annotations
import csv
import hashlib
import io
import os
import stat
import re
from pathlib import Path
from pydantic import ValidationError
from finsec.domain.errors import DomainError
from finsec.domain.transactions import Transaction, SourceRow, Dataset
from finsec.domain.types import utc, minor

MAX_BYTES=5_000_000
REQUIRED={'transaction_id','timestamp','sender_id','receiver_id','amount','currency'}
OPTIONAL={'description','sender_name','receiver_name'}

# Validate quote transitions separately: csv.reader(strict=True) tolerates quotes inside unquoted fields.
def check_syntax(text: str):
    state='start'; i=0
    while i<len(text):
        c=text[i]; i+=1
        if state=='quoted':
            if c=='"': state='closed'
            continue
        if state=='closed' and c=='"': state='quoted'; continue
        if c==',': state='start'; continue
        if c=='\r':
            if i>=len(text) or text[i]!='\n': raise DomainError('BAD_CSV','Ожидается LF или CRLF')
            i+=1; state='start'; continue
        if c=='\n': state='start'; continue
        if state=='closed' or (c=='"' and state!='start'): raise DomainError('BAD_CSV','Некорректные кавычки CSV')
        state='quoted' if c=='"' else 'plain'
    if state=='quoted': raise DomainError('BAD_CSV','Незакрытые кавычки CSV')

def parse_csv(data: bytes, *, source_kind='csv', generator_manifest=None) -> Dataset:
    if len(data)>MAX_BYTES: raise DomainError('FILE_TOO_LARGE','Файл превышает 5 МБ')
    try: text=data.decode('utf-8-sig',errors='strict')
    except UnicodeError: raise DomainError('BAD_ENCODING','Требуется UTF-8') from None
    check_syntax(text)
    reader=csv.reader(io.StringIO(text,newline=''),strict=True)
    try:
        header=next(reader,None)
        if header is None: raise DomainError('EMPTY_DATASET','Пустой файл')
        if len(header)!=len(set(header)) or not REQUIRED<=set(header) or not set(header)<=REQUIRED|OPTIONAL:
            raise DomainError('BAD_HEADER','Некорректные заголовки CSV')
        if reader.line_num!=1: raise DomainError('BAD_HEADER','Заголовок должен занимать одну строку')
        rows=[]; seen=set(); prev=1
        for n,values in enumerate(reader,1):
            if n>10000: raise DomainError('TOO_MANY_ROWS','Более 10 000 операций',n)
            if len(values)!=len(header): raise DomainError('BAD_CSV','Неверное количество ячеек',n,details_safe={'line_start':prev+1})
            r=dict(zip(header,values))
            def err(code,msg,field): return DomainError(code,msg,n,field,{'line_start':prev+1,'line_end':reader.line_num})
            if r['transaction_id'] in seen: raise err('DUPLICATE_ID','Повтор идентификатора','transaction_id')
            if r['currency']!='RUB': raise err('UNSUPPORTED_CURRENCY','Допускается только RUB','currency')
            if r['sender_id']==r['receiver_id']: raise err('SELF_TRANSFER','Самоперевод запрещён','receiver_id')
            try: t=utc(r['timestamp'])
            except ValueError: raise err('BAD_FIELD','Некорректное время','timestamp') from None
            try: m=minor(r['amount'])
            except ValueError: raise err('BAD_FIELD','Некорректная сумма','amount') from None
            try:
                x=Transaction(transaction_id=r['transaction_id'],timestamp=t,sender_id=r['sender_id'],receiver_id=r['receiver_id'],amount_minor=m,currency='RUB',description=r.get('description',''),sender_name=r.get('sender_name',''),receiver_name=r.get('receiver_name',''),source=SourceRow(record_no=n,line_start=prev+1,line_end=reader.line_num,raw_timestamp=r['timestamp'],raw_amount=r['amount']))
            except ValidationError as e: raise err('BAD_FIELD','Некорректное поле',str(e.errors(include_input=False)[0]['loc'][0]) if e.errors(include_input=False)[0]['loc'] else None) from None
            seen.add(x.transaction_id); rows.append(x); prev=reader.line_num
    except csv.Error: raise DomainError('BAD_CSV','Некорректный CSV',details_safe={'line':reader.line_num}) from None
    if not rows: raise DomainError('EMPTY_DATASET','Нет операций')
    return Dataset.create(source_kind=source_kind,source_sha256=hashlib.sha256(data).hexdigest(),transactions=rows,generator_manifest=generator_manifest)

def read_local(path: str | Path, limit: int) -> bytes:
    try:
        fd=os.open(path,os.O_RDONLY|getattr(os,'O_NONBLOCK',0)|getattr(os,'O_NOFOLLOW',0))
        with os.fdopen(fd,'rb') as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode): raise DomainError('IO_ERROR','Требуется обычный локальный файл')
            data=f.read(limit+1)
    except (OSError,ValueError,TypeError): raise DomainError('IO_ERROR','Не удалось прочитать файл') from None
    if len(data)>limit: raise DomainError('FILE_TOO_LARGE','Превышен допустимый размер файла')
    return data

def load_csv(path: str | Path) -> Dataset:
    return parse_csv(read_local(path,MAX_BYTES))
