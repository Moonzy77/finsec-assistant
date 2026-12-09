from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
from .generator import GeneratorSpec,write_artifacts
from .reference import load_generated,evaluate
from .metrics import compare


def read(path): return json.loads(Path(path).read_text(encoding='utf-8'))


def write(path,obj):
    p=Path(path); p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('x',encoding='utf-8') as f: json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False); f.write('\n')


def main():
    parser=argparse.ArgumentParser(description='Калибровочная мастерская; независимый контроль не поддерживается')
    sub=parser.add_subparsers(dest='command',required=True)
    gen=sub.add_parser('generate'); gen.add_argument('--size',type=int,required=True); gen.add_argument('--seed',type=int,required=True); gen.add_argument('--csv',required=True); gen.add_argument('--evaluation-dir',required=True)
    ref=sub.add_parser('reference'); ref.add_argument('--csv',required=True); ref.add_argument('--out',required=True)
    cmp=sub.add_parser('compare'); cmp.add_argument('--csv',required=True); cmp.add_argument('--truth',required=True); cmp.add_argument('--review',required=True); cmp.add_argument('--prediction',required=True); cmp.add_argument('--out',required=True)
    a=parser.parse_args()
    if a.command=='generate': write_artifacts(GeneratorSpec(a.size,a.seed),Path(a.csv),Path(a.evaluation_dir)); return
    data=Path(a.csv).read_bytes(); rows=load_generated(data)
    if a.command=='reference': write(a.out,{'engine_id':'architecture-reference-v1','status':'complete','dataset_sha256':hashlib.sha256(data).hexdigest(),'events':evaluate(rows)}); return
    write(a.out,compare(data,{x.id for x in rows},read(a.truth),read(a.prediction),read(a.review)))

if __name__=='__main__': main()
