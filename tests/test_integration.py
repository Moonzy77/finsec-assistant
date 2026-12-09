from pathlib import Path
from threading import Event,Thread
import json
import pytest
from pydantic import ValidationError
from finsec.application.service import CaseService
from finsec.application.fingerprints import materials_digest
from finsec.domain.cases import ViewFilters
from finsec.domain.errors import DomainError
from finsec.domain.transactions import Dataset
from finsec.domain.findings import RuleSpec
from finsec.analysis.registry import default_rules
from finsec.analysis.engine import analyze
from finsec.analysis.budget import AnalysisBudget
from finsec.ingestion.csv_reader import parse_csv
from finsec.persistence.codec import strict_json
from finsec.synthetic.generator import GeneratorSpec,generate
from finsec.reports.html_report import render_html
from conftest import make_csv

@pytest.fixture
def demo():
    s=CaseService();s.open_demo();s.run_analysis();return s

def test_demo(demo):
    a=demo.snapshot().analysis
    assert a.summary.model_dump()=={'transaction_count':1000,'total_minor':1185393332,'finding_count':65,'flagged_transaction_count':144,'flagged_minor':809994158}
    assert [len(r.findings) for r in a.rule_runs]==[9,8,21,6,7,14]
    p=demo.propose_materials();assert len(p.proposed_tx_ids)==153;assert not p.confirmed_tx_ids
    demo.confirm_materials(p.proposed_tx_ids);v=demo.get_views('selection');assert len(v.timeline)==153
    assert sum(e.count for e in v.graph.edges)==153
    assert sum(e.total_minor for e in v.graph.edges)==sum(t.amount_minor for t in v.timeline)
    assert sum(c.in_minor for c in v.participants)==sum(c.out_minor for c in v.participants)
    assert len(v.full_findings)==65

def test_roundtrip(demo,tmp_path):
    p=demo.propose_materials();demo.confirm_materials(p.proposed_tx_ids);demo.generate_conclusion()
    path=tmp_path/'case.json';demo.save_case(path);original=demo.snapshot();fresh=CaseService();assert fresh.open_case(path)==original
    fresh.export_html(tmp_path/'report.html');text=(tmp_path/'report.html').read_text();assert 'Актуальное заключение отсутствует' in text;assert '65' in text

def test_snapshot_isolated(demo):
    d=demo.snapshot();d.dataset.transactions.clear();d.analysis.facts.clear();assert len(demo.snapshot().dataset.transactions)==1000;assert demo.snapshot().analysis.facts

def test_filter_does_not_change_materials(demo):
    p=demo.propose_materials();demo.confirm_materials(p.proposed_tx_ids);c=demo.snapshot();v=demo.get_views('selection',ViewFilters(transaction_ids=[p.proposed_tx_ids[0]]));assert v.visible_transaction_count==1 and v.scope_transaction_count==153;assert materials_digest(c)==materials_digest(demo.snapshot());assert demo.snapshot()==c

def test_partial_finding(demo):
    f=next(r.findings[0] for r in demo.snapshot().analysis.rule_runs if r.rule_id=='R-04');demo.confirm_materials([f.transaction_ids[0]]);v=demo.get_views('selection');assert f.finding_id in {x.finding_id for x in v.partial_findings};assert f.finding_id not in {x.finding_id for x in v.full_findings}

def test_atomic_bad_import(demo,tmp_path):
    p=tmp_path/'bad.csv';p.write_bytes(b'wrong');before=demo.snapshot()
    with pytest.raises(DomainError):demo.import_csv(p)
    assert demo.snapshot()==before

def test_rules_invalidate(demo):
    demo.confirm_materials([demo.snapshot().dataset.transactions[0].transaction_id]);assert demo.generate_conclusion().error_code=='MODEL_UNAVAILABLE'
    c=demo.set_enabled_rules(['R-07']);assert c.analysis is None and c.selection is None and c.conclusion.status=='stale'
    a=demo.run_analysis();assert len([r for r in a.rule_runs if r.status=='disabled'])==5

def test_cancel_clears_previous_result(demo):
    token=Event();token.set()
    with pytest.raises(DomainError):demo.run_analysis(cancel=token)
    assert demo.snapshot().analysis is None

def test_invalid_selection(demo):
    with pytest.raises(DomainError):demo.confirm_materials(['missing'])
    with pytest.raises(DomainError):demo.confirm_materials([])
    with pytest.raises(DomainError):demo.propose_materials(['missing'])

def test_partial_open(tmp_path):
    s=CaseService();s.new_case('Плотный набор');d=make_csv([(i,'A','B',1000000) for i in range(20)]+[(100+i,'B','C',1000000) for i in range(20)]);p=tmp_path/'in.csv';p.write_bytes(d);s.import_csv(p);a=s.run_analysis(AnalysisBudget(per_rule_events=2));assert a.status=='partial';path=tmp_path/'case.json';s.save_case(path);c=s.open_case(path);assert c.analysis is None and c.dataset is not None and s.open_notices

@pytest.mark.parametrize('kind',['sum','fact','version','digest','extra','conclusion'])
def test_tamper(demo,tmp_path,kind):
    path=tmp_path/'case.json';demo.save_case(path);data=json.loads(path.read_bytes());c=data['case']
    if kind=='sum':c['analysis']['summary']['total_minor']+=1
    elif kind=='fact':c['analysis']['facts'][0]['method']='changed'
    elif kind=='version':data['schema_version']='2.0'
    elif kind=='digest':c['dataset']['dataset_digest']='0'*64
    elif kind=='extra':c['x']=1
    else:c['conclusion']['status']='valid'
    path.write_text(json.dumps(data));before=demo.snapshot()
    with pytest.raises(DomainError):demo.open_case(path)
    assert demo.snapshot()==before

@pytest.mark.parametrize('data',[b'{"a":1,"a":2}',b'{"a":NaN}',b'{"a":Infinity}',b'{"a":1.0}',b'['*41+b']'*41,b'{}{}',b'\xff'])
def test_json_reject(data):
    with pytest.raises(DomainError):strict_json(data)

def test_html_escape(tmp_path):
    s=CaseService();s.new_case('<script>x</script>','<img src=x onerror=alert(1)>');p=tmp_path/'csv';p.write_bytes(make_csv([(0,'A','B',1,'<script>test</script>')]));s.import_csv(p);s.run_analysis();html=render_html(s.snapshot()).decode();assert '<script>' not in html and '<img' not in html;assert '&lt;script&gt;' in html;assert 'default-src' in html

def test_atomic_save_error(demo,tmp_path,monkeypatch):
    p=tmp_path/'case';p.write_bytes(b'old')
    def failure(*args):raise OSError('synthetic')
    monkeypatch.setattr('finsec.persistence.case_json.os.replace',failure)
    with pytest.raises(DomainError):demo.save_case(p)
    assert p.read_bytes()==b'old';assert list(tmp_path.iterdir())==[p]

def test_generation_isolated():
    s=CaseService();s.new_case('Synthetic');spec=GeneratorSpec(100,77);d=s.generate_dataset(spec);raw=generate(spec)
    assert d.source_sha256==parse_csv(raw.csv_bytes).source_sha256
    dumped=d.model_dump_json();assert 'ground_truth' not in dumped and 'review_queue' not in dumped

def test_thread_lock(demo,monkeypatch):
    entered=Event();release=Event();errors=[];original=analyze
    def slow(*args,**kwargs):
        entered.set();assert release.wait(5);return original(*args,**kwargs)
    monkeypatch.setattr('finsec.application.service.analyze',slow)
    def work():
        try:demo.run_analysis()
        except Exception as e:errors.append(e)
    t=Thread(target=work);t.start()
    try:
        assert entered.wait(5)
        with pytest.raises(DomainError):demo.new_case('New')
    finally:release.set();t.join(10)
    assert not t.is_alive() and not errors

def test_rule_spec_roundtrip():
    for r in default_rules():assert RuleSpec.model_validate_json(r.model_dump_json())==r

def test_priority_and_unique_totals(dataset):
    d=dataset([(0,'A','B',20000000),(1,'A','B',20000000),(2,'B','C',20000000),(3,'C','A',20000000)]);a=analyze(d,default_rules());f=[x for r in a.rule_runs for x in r.findings];assert any(x.priority=='high' for x in f);assert a.summary.flagged_minor<=a.summary.total_minor;assert all(i in {q.fact_id for q in a.facts} for x in f for i in x.fact_ids)

def test_generator_copy():
    root=Path(__file__).resolve().parents[1]
    assert (root/'src/finsec/synthetic/generator.py').read_bytes()==(root/'evaluation/calibration_candidate1/calibration_workbench/generator.py').read_bytes()
