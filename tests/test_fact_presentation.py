import pytest
from finsec.domain.findings import Fact
from finsec.domain.types import Ratio
from finsec.presentation.facts import label, fact_text, format_fact
from finsec.application.service import CaseService
from finsec.web import state_of
from finsec.reports.html_report import render_html

@pytest.mark.parametrize('kind,method,value,unit,expected', [
    ('amount_minor','edge_amount_3',15040000,'коп.','150\u00a0400,00 ₽'),
    ('amount_minor','history_median',6630010,'коп.','66\u00a0300,10 ₽'),
    ('amount_minor','history_median',Ratio(numerator=201,denominator=2),'коп.','1,005 ₽'),
    ('amount_minor','current_amount',99999999999999,'коп.','999\u00a0999\u00a0999\u00a0999,99 ₽'),
    ('duration_seconds','cycle_span',131400,'с','1 д. 12 ч. 30 мин.'),
    ('duration_seconds','history_window',2592000,'с','30 д.'),
    ('duration_seconds','window_span',1380,'с','23 мин.'),
    ('duration_seconds','elapsed',0,'с','0 с'),
    ('ratio','max_relative_difference',Ratio(numerator=3,denominator=50),'отношение','6 %'),
    ('ratio','current_to_median',Ratio(numerator=63000077,denominator=6630010),'отношение','≈ 9,5 ×'),
    ('ratio','baseline_median',Ratio(numerator=3,denominator=2),'отношение','1,5 шт.'),
    ('text','chronological_ids','T000014 → T000128 → T000183','текст','T000014 → T000128 → T000183'),
    ('count','window_count',3,'шт.','3 шт.'),
])
def test_readable_fact(kind,method,value,unit,expected):
    f=Fact(fact_id='K-test',kind=kind,value=value,unit=unit,scope='finding',source_tx_ids=['T1'],method=method)
    original=f.model_dump_json()
    assert fact_text(f)==expected
    assert f.model_dump_json()==original
    assert label(f)!='Показатель анализа'

def test_full_demo_facts_shared_by_web_and_html():
    s=CaseService();s.open_demo();s.run_analysis();case=s.snapshot()
    original=case.model_dump_json();view=state_of(s);html=render_html(case).decode()
    for f in case.analysis.facts:
        row=view['facts'][f.fact_id]
        assert row['method']==label(f)!='Показатель анализа'
        assert (row['value'],row['unit'])==format_fact(f)
        assert row['unit'] not in ('коп.','текст','отношение')
        assert fact_text(f) in html
    assert case.model_dump_json()==original
