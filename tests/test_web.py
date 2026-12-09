"""Browser API contract: local HTTP test only; never bind a network interface in tests."""
from base64 import b64encode
from http.client import HTTPConnection
from threading import Thread
from time import monotonic, sleep
import json
import pytest
from finsec.web import Server, Workspace, SerialBackend
from finsec.application.service import CaseService
from finsec.domain.errors import DomainError
from finsec.llm.context import SYSTEM, build

@pytest.fixture
def server():
    accounts={name:(f'{name}-test-password-only',Workspace(CaseService())) for name in ('analyst1','analyst2')}
    srv=Server(('127.0.0.1',0),None,'http://127.0.0.1:0',accounts=accounts)
    srv.origin=f'http://127.0.0.1:{srv.server_port}';srv.host_header=srv.origin.split('//')[1]
    t=Thread(target=srv.serve_forever,daemon=True);t.start()
    yield srv
    srv.shutdown();srv.server_close();t.join(2)

def req(s, path, user=None, body=None, csrf=None, origin=None, host=None):
    h={}
    if user:h['Authorization']='Basic '+b64encode(f'{user}:{user}-test-password-only'.encode()).decode()
    if body is not None:h.update({'Content-Type':'application/json','Origin':origin or s.origin,'X-Finsec-CSRF':csrf or ''})
    if host:h['Host']=host
    c=HTTPConnection('127.0.0.1',s.server_port,timeout=10)
    try:
        c.request('POST' if body is not None else 'GET',path,json.dumps(body).encode() if body is not None else None,h)
        r=c.getresponse();data=r.read();return r.status,data
    finally:c.close()

def state(s,user):
    code,b=req(s,'/api/state',user);assert code==200;return json.loads(b)

def wait(s,user):
    end=monotonic()+10
    while monotonic()<end:
        d=state(s,user)
        if not d['busy']:return d
        sleep(.05)
    raise AssertionError('job timeout')

def test_accounts_and_exports_are_isolated(server):
    a,b=state(server,'analyst1'),state(server,'analyst2')
    assert a['csrf']!=b['csrf'] and a['account']=='analyst1' and b['account']=='analyst2'
    assert req(server,'/api/new','analyst1',{'title':'ALPHA_PRIVATE'},a['csrf'])[0]==202
    assert wait(server,'analyst1')['data']['case']['title']=='ALPHA_PRIVATE'
    assert state(server,'analyst2')['data']['case'] is None
    assert req(server,'/export/json','analyst2')[0]==409
    assert req(server,'/api/new','analyst2',{'title':'BETA_PRIVATE'},b['csrf'])[0]==202
    assert wait(server,'analyst2')['data']['case']['title']=='BETA_PRIVATE'
    for user,own,other in [('analyst1',b'ALPHA_PRIVATE',b'BETA_PRIVATE'),('analyst2',b'BETA_PRIVATE',b'ALPHA_PRIVATE')]:
        code,content=req(server,'/export/json',user);assert code==200 and own in content and other not in content

def test_authorization_and_origin(server):
    for path in ('/','/api/state','/export/json','/app.js'):
        assert req(server,path)[0]==401
    assert req(server,'/api/state','unknown')[0]==401
    a,b=state(server,'analyst1'),state(server,'analyst2')
    for token,origin in [(b['csrf'],server.origin),(a['csrf'],'https://invalid.example')]:
        assert req(server,'/api/new','analyst1',{'title':'bad'},token,origin)[0]==403
    assert req(server,'/api/state','analyst1',host='invalid.example')[0]==403
    assert state(server,'analyst1')['data']['case'] is None

def test_model_is_serialized():
    class Double:
        def request(self,*a,**kw):return 'ok'
    backend=SerialBackend(Double())
    backend.lock.acquire()
    try:
        with pytest.raises(DomainError) as err:backend.request(None)
        assert err.value.code=='MODEL_BUSY'
    finally:backend.lock.release()
    assert backend.request(None)=='ok'

def test_prompt_has_semantic_fact_labels():
    s=CaseService();s.open_demo();s.run_analysis();s.confirm_materials(s.propose_materials().proposed_tx_ids)
    evidence=build(s.snapshot())
    assert evidence.data['fact_catalog'] and all(x['method'] for x in evidence.data['fact_catalog'].values())
    assert 'экономический смысл' in SYSTEM and 'Общие ограничения уже отображаются' in SYSTEM

def test_structured_conclusion_preserves_fact_ids():
    from test_llm_local import Double, ready
    from finsec.web import conclusion_view
    s=ready(Double())
    v=conclusion_view(s.snapshot())
    assert v['scope']['findings']>0 and not v['sections']
    assert s.generate_conclusion().status=='valid'
    v=conclusion_view(s.snapshot())
    assert v['sections'][0]['title']=='Ключевой вывод'
    assert all(f['id'].startswith('K-') and f['operations'] for f in v['facts'])
    assert all(f['id'].startswith('F-') and f['operations'] for f in v['findings'])

def test_demo_metrics_and_graph_roundtrip(server):
    user='analyst1'; csrf=state(server,user)['csrf']
    assert req(server,'/api/demo',user,{},csrf)[0]==202
    d=wait(server,user)['data']; assert d['case']['count']==1000
    assert req(server,'/api/analyze',user,{'rules':[r['id'] for r in d['rules']]},csrf)[0]==202
    d=wait(server,user)['data']; assert d['analysis']['summary']['finding_count']==65
    graph=d['views']['dataset']['graph']; assert len(graph['nodes'])==552 and graph['edges']
    assert req(server,'/api/propose',user,{},csrf)[0]==202
    d=wait(server,user)['data']; ids=d['selection']['proposed_tx_ids']; assert ids
    assert req(server,'/api/confirm',user,{'ids':[]},csrf)[0]==202
    assert wait(server,user)['error']['code']=='SELECTION_INVALID'
    assert req(server,'/api/confirm',user,{'ids':ids},csrf)[0]==202
    d=wait(server,user)['data']; assert d['selection']['status']=='confirmed'
    assert d['conclusion']['structured']['scope']['operations']<=22
    code,blob=req(server,'/export/json',user);assert code==200
    c=HTTPConnection('127.0.0.1',server.server_port,timeout=10)
    try:
        c.request('POST','/api/open',blob,{'Authorization':'Basic '+b64encode(f'{user}:{user}-test-password-only'.encode()).decode(),'Content-Type':'application/octet-stream','Origin':server.origin,'X-Finsec-CSRF':csrf})
        res=c.getresponse();assert res.status==202;res.read()
    finally:c.close()
    restored=wait(server,user)['data']; assert restored['analysis']['summary']==d['analysis']['summary']
    assert restored['selection']['confirmed_tx_ids']==d['selection']['confirmed_tx_ids']
    assert req(server,'/export/html',user)[0]==200


def test_metrics_are_verified():
    from finsec.web import finding_metrics, KEY_METRICS
    from finsec.analysis.registry import RULES
    from finsec.domain.types import money
    s=CaseService();s.open_demo();s.run_analysis()
    a=s.snapshot().analysis
    assert set(KEY_METRICS)==set(RULES)
    facts={f.fact_id:f for f in a.facts}
    for run in a.rule_runs:
        for finding in run.findings:
            metrics=finding_metrics(finding,a.facts)
            assert metrics and len(metrics)<=3
            assert all(m['fact_id'] in finding.fact_ids for m in metrics)
            for m in metrics:
                f=facts[m['fact_id']]
                if f.kind=='amount_minor' and type(f.value) is int:
                    assert m['value'].replace('\u00a0','')==money(f.value).replace('.',',') and m['unit']=='₽'


def test_case_250_42_wire_and_fact_view():
    from finsec.synthetic.generator import GeneratorSpec
    from finsec.web import conclusion_view
    from finsec.llm.context import SYSTEM,build
    from finsec.llm.backend import response_schema, MAX_REQUEST
    from finsec.domain.types import canonical
    from test_llm_local import Double
    s=CaseService(backend=Double());s.new_case('FIN-TEST');s.generate_dataset(GeneratorSpec(250,42));s.run_analysis();s.confirm_materials(s.propose_materials().proposed_tx_ids)
    evidence=build(s.snapshot())
    assert 'посреднические расчёты' not in SYSTEM
    assert 'Альтернативы только в alternative' in SYSTEM
    assert len(canonical({'messages':[{'role':'system','content':SYSTEM+'X'*900},{'role':'user','content':canonical(evidence.data).decode()}], 'response_format':{'type':'json_object','schema':response_schema(evidence)}})) < MAX_REQUEST
    assert s.generate_conclusion().status=='valid'
    v=conclusion_view(s.snapshot())
    assert v['findings'] and all(f['metrics'] for f in v['findings'])
    assert all(m['fact_id'] in {k['id'] for k in v['facts']} for f in v['findings'] for m in f['metrics'])
