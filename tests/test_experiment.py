import json, sys
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
import pytest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'evaluation'))
from run_llm_experiment import cases, raw_model, execute


def test_cases_frozen():
    assert len(cases())==30 and len(set(cases()))==30
    assert all(n==22 for n,_ in cases()[:20]) and cases(True)==[(100,123)]

@pytest.mark.parametrize('bad',[False,True,'invalid_json'])
def test_raw_baseline_transport(bad):
    seen=[]
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers['Content-Length'])));seen.append(body)
            result={'summary':'Наблюдение','hypothesis':'Версия','alternative':'Альтернатива','missing':'Сведения','action':'Проверка','refs':['NOPE' if bad is True else 'T1']}
            data=json.dumps({'choices':[{'finish_reason':'stop','message':{'role':'assistant','content':'not JSON' if bad=='invalid_json' else json.dumps(result)}}], 'timings':{'predicted_per_second':9.2}}).encode()
            self.send_response(200);self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    with ThreadingHTTPServer(('127.0.0.1',0),H) as server:
        t=Thread(target=server.serve_forever);t.start()
        try: result=raw_model([SimpleNamespace(transaction_id='T1',sender_id='A',receiver_id='B',timestamp='2026-01-01T00:00:00Z',amount_minor=100)],server.server_port)
        finally:server.shutdown();t.join()
    assert result['status']==('failed' if bad else 'format_valid_not_expert_reviewed')
    assert 'fact_catalog' not in seen[0]['messages'][1]['content']


def test_python_only_smoke_no_fabricated_results(tmp_path):
    out=tmp_path/'run';execute(out,8080,smoke=True,python_only=True)
    summary=json.loads((out/'summary.json').read_text()); assert summary['cases']==1 and summary['hybrid_attempted']==0
    assert summary['valid_rate'] is None and summary['acceptance']=='not_established'
