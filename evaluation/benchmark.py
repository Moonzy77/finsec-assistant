from __future__ import annotations
import csv,io,json,platform,tempfile,time,statistics
from argparse import ArgumentParser
from datetime import datetime,timedelta,timezone
from pathlib import Path
from finsec.application.service import CaseService
from finsec.synthetic.generator import GeneratorSpec,generate
from finsec.ingestion.csv_reader import parse_csv
from finsec.analysis.engine import analyze
from finsec.analysis.registry import default_rules
import pydantic
ROOT=Path(__file__).resolve().parents[1]

def timed(fn):
    t=time.perf_counter();v=fn();return v,time.perf_counter()-t

def main():
    p=ArgumentParser();p.add_argument('--size',type=int,choices=[1000,10000]);p.add_argument('--dense',action='store_true');p.add_argument('--repeat',type=int,default=5);p.add_argument('--append',action='store_true');a=p.parse_args()
    result={'platform':'анонимные','python':platform.python_version(),'pydantic':pydantic.__version__,'generator':'1.1.0-candidate.1','note':'Linux development environment; not target platform acceptance'}
    if a.dense:
        out=io.StringIO();w=csv.writer(out,lineterminator='\n');w.writerow(['transaction_id','timestamp','sender_id','receiver_id','amount','currency']);start=datetime(2026,1,1,tzinfo=timezone.utc)
        for i in range(10000):
            x,y=[('A','B'),('B','C'),('C','A')][i%3];w.writerow([f'T{i:05}',(start+timedelta(seconds=i)).isoformat().replace('+00:00','Z'),x,y,'20000','RUB'])
        d=parse_csv(out.getvalue().encode());analysis,elapsed=timed(lambda:analyze(d,default_rules()));assert analysis.status=='partial'
        result.update(n=10000,sha256=d.source_sha256,seconds=elapsed,status=analysis.status,rules={r.rule_id:{'status':r.status,'limits':[x.code for x in r.limitations],'diagnostics':r.diagnostics} for r in analysis.rule_runs});label='dense'
    elif a.size:
        n=a.size;g=generate(GeneratorSpec(n,922));records=[]
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);csvfile=p/'transactions.csv';csvfile.write_bytes(g.csv_bytes)
            for i in range(a.repeat):
                s=CaseService();s.new_case('Synthetic benchmark');d,ti=timed(lambda:s.import_csv(csvfile));analysis,ta=timed(s.run_analysis);sel=s.propose_materials()
                if sel.proposed_tx_ids:s.confirm_materials(sel.proposed_tx_ids)
                scope='selection' if sel.proposed_tx_ids else 'dataset'
                _,tv=timed(lambda:s.get_views(scope));_,th=timed(lambda:s.export_html(p/'report.html'));_,ts=timed(lambda:s.save_case(p/'case.json'));opened,to=timed(lambda:CaseService().open_case(p/'case.json'))
                assert analysis.status=='complete' and opened.analysis==analysis
                records.append(dict(import_s=ti,analysis_s=ta,views_s=tv,html_s=th,save_s=ts,open_s=to));print(n,i+1,records[-1],flush=True)
            result.update(n=n,sha256=d.source_sha256,findings=analysis.summary.finding_count,status=analysis.status,records=records,median={k:statistics.median(r[k] for r in records) for k in records[0]},max={k:max(r[k] for r in records) for k in records[0]});label=str(n)
    else: p.error('Choose --size or --dense')
    target=ROOT/f'docs/results/benchmark_diagnostic_{label}.json'
    if a.append and target.exists():
        raise ValueError('Cannot combine measurements from anonymized environments. Save separate runs.')
    target.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n');print(result,flush=True)
if __name__=='__main__':main()
