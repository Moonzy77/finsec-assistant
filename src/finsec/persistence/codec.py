from __future__ import annotations
import json
from finsec.domain.errors import DomainError
MAX_JSON_BYTES=64_000_000
MAX_DEPTH=40
MAX_ITEMS=2_000_000

def strict_json(data:bytes):
    if len(data)>MAX_JSON_BYTES: raise DomainError('FILE_TOO_LARGE','JSON превышает установленный предел')
    try: text=data.decode('utf-8')
    except UnicodeError: raise DomainError('BAD_ENCODING','JSON должен быть UTF-8') from None
    # Bound nesting and structural tokens before allocating nested parsed objects.
    depth=items=0; quoted=escaped=False
    for ch in text:
        if quoted:
            if escaped: escaped=False
            elif ch=='\\': escaped=True
            elif ch=='"': quoted=False
        elif ch=='"': quoted=True;items+=1
        elif ch in '[{': depth+=1;items+=1
        elif ch in ']}': depth-=1
        elif ch==',': items+=1
        if depth>MAX_DEPTH or items>MAX_ITEMS or depth<0: raise DomainError('JSON_INVALID','Превышены структурные пределы JSON')
    def pairs(xs):
        result={}
        for k,v in xs:
            if k in result: raise ValueError('Повтор ключа')
            result[k]=v
        return result
    def bad(_): raise ValueError('Недопустимое число')
    try: return json.loads(text,object_pairs_hook=pairs,parse_constant=bad,parse_float=bad)
    except (ValueError,RecursionError): raise DomainError('JSON_INVALID','Некорректный JSON') from None
