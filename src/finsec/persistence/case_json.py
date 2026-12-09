from __future__ import annotations
import os
import tempfile
from pathlib import Path
from pydantic import ValidationError
from finsec.domain.cases import Case
from finsec.domain.conclusions import ConclusionState
from finsec.domain.errors import DomainError
from finsec.domain.types import canonical
from finsec.ingestion.csv_reader import read_local
from finsec.analysis.engine import analyze
from finsec.analysis.registry import validate_rules
from finsec.investigation.selection import propose_materials
from finsec.application.fingerprints import materials_digest
from finsec.llm.context import build, validate, CONTEXT_VERSION, PROMPT_VERSION
from .codec import strict_json,MAX_JSON_BYTES
APP_VERSION='0.1.0.dev1'

def atomic_write(path,data,limit=MAX_JSON_BYTES):
    if len(data)>limit: raise DomainError('FILE_TOO_LARGE','Результат превышает предел сохранения')
    temp=None
    try:
        path=Path(path)
        with tempfile.NamedTemporaryFile(mode='wb',dir=path.parent,prefix='.finsec-',delete=False) as f:
            temp=Path(f.name);f.write(data);f.flush();os.fsync(f.fileno())
        os.replace(temp,path);temp=None
    except (OSError,ValueError,TypeError): raise DomainError('IO_ERROR','Не удалось сохранить файл') from None
    finally:
        if temp is not None:
            try: temp.unlink(missing_ok=True)
            except OSError: pass

def save_case(case:Case,path):
    data=canonical(dict(format='finsec.case',schema_version='1.0',app_version=APP_VERSION,case=case.model_dump(mode='json')))
    # Same parser limits for writer and reader, not only byte limits.
    strict_json(data)
    atomic_write(path,data)

def open_case(path):
    obj=strict_json(read_local(path,MAX_JSON_BYTES))
    if not isinstance(obj,dict) or set(obj)!={'format','schema_version','app_version','case'} or obj.get('format')!='finsec.case' or obj.get('schema_version')!='1.0' or type(obj.get('app_version')) is not str:
        raise DomainError('UNSUPPORTED_SCHEMA','Неподдерживаемый формат дела')
    try: case=Case.model_validate(obj['case'])
    except (ValidationError,ValueError,TypeError): raise DomainError('INTEGRITY_MISMATCH','Неверные поля или целостность дела') from None
    validate_rules(case.rules); notices=[]
    if case.analysis:
        actual=analyze(case.dataset,tuple(case.rules))
        if case.analysis.status!='complete' or actual.status!='complete':
            notices.append('Сохранённый или повторный анализ неполон; требуется повторный анализ.')
            case=case.model_copy(update={'analysis':None,'selection':None,'conclusion':ConclusionState(status='stale')})
        elif actual!=case.analysis: raise DomainError('INTEGRITY_MISMATCH','Пересчитанные результаты не совпадают с сохранёнными')
        elif case.selection:
            expected=propose_materials(actual,case.selection.seed_finding_ids,case.dataset)
            if expected.proposed_tx_ids!=case.selection.proposed_tx_ids: raise DomainError('INTEGRITY_MISMATCH','Предложение материалов не совпадает с пересчётом')
    c=case.conclusion
    if c.status=='valid':
        try:
            evidence=build(case)
            if (c.materials_digest!=materials_digest(case) or c.context_digest!=evidence.fingerprint
                    or c.context_version!=CONTEXT_VERSION or c.prompt_version!=PROMPT_VERSION or c.schema_version!='1.0'):
                raise DomainError('STALE_RESULT','Отпечаток заключения не совпадает')
            validate(c.payload,evidence)
        except DomainError:
            case=case.model_copy(update={'conclusion':ConclusionState(status='stale')})
            notices.append('Сохранённое заключение не прошло повторную проверку и не показано.')
        else:
            notices.append('Проверены материалы и ссылки сохранённого заключения, не авторство текста.')
    elif c.status=='running':
        case=case.model_copy(update={'conclusion':ConclusionState(status='stale')})
    return case,notices
