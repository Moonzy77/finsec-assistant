from argparse import ArgumentParser
from pathlib import Path
import json
from finsec.application.service import CaseService
from finsec.domain.errors import DomainError
from finsec.llm.backend import LoopbackBackend

def main():
    p=ArgumentParser(description='Finsec — проверка независимого ядра на синтетических данных')
    p.add_argument('--csv',type=Path);p.add_argument('--demo',action='store_true');p.add_argument('--json',type=Path);p.add_argument('--html',type=Path)
    p.add_argument('--llm-port',type=int,metavar='PORT',help='Явно подключить llama.cpp на 127.0.0.1')
    args=p.parse_args()
    if args.llm_port is not None and not 1<=args.llm_port<=65535:p.error('Некорректный локальный порт')
    s=CaseService(backend=LoopbackBackend(args.llm_port) if args.llm_port is not None else None)
    if bool(args.csv)==args.demo: p.error('Выберите --csv или --demo')
    try:
        if args.demo:s.open_demo()
        else:s.new_case('Синтетическое расследование');s.import_csv(args.csv)
        a=s.run_analysis();sel=s.propose_materials()
        if sel.proposed_tx_ids:s.confirm_materials(sel.proposed_tx_ids)
        conclusion=s.generate_conclusion() if args.llm_port is not None and sel.proposed_tx_ids else None
        if args.json:s.save_case(args.json)
        if args.html:s.export_html(args.html)
        print(json.dumps({'status':a.status,'summary':a.summary.model_dump(),'rules':{r.rule_id:r.status for r in a.rule_runs},'conclusion':conclusion.status if conclusion else 'not_requested','llm_error':conclusion.error_code if conclusion else None},ensure_ascii=False))
    except DomainError as exc:p.exit(2,f'{exc.code}: {exc.message_ru}\n')
if __name__=='__main__':main()
