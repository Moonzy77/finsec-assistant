from finsec.presentation.names import participant_name, participant_names
from finsec.application.service import CaseService
from finsec.synthetic.generator import GeneratorSpec
from finsec.web import state_of
from finsec.reports.html_report import render_html


def test_exact_suffix_only():
    assert participant_name('Поставщик 000001 (синт.)') == 'Поставщик 000001'
    assert participant_name('ООО (синт.) Север') == 'ООО (синт.) Север'
    assert participant_name('Обычная организация') == 'Обычная организация'
    assert participant_names(['А (синт.)', 'А']) == ['А']


def test_display_only_and_html():
    s = CaseService()
    s.new_case('Synthetic test')
    s.generate_dataset(GeneratorSpec(100, 123))
    before = s.snapshot().model_dump_json()
    assert '(синт.)' in before
    v = state_of(s)['views']['dataset']
    assert v['participants'] and v['graph']['nodes']
    assert all('(синт.)' not in n for p in v['participants'] for n in p['name_variants'])
    assert all('(синт.)' not in n['display_name'] for n in v['graph']['nodes'])
    assert '(синт.)' not in render_html(s.snapshot()).decode()
    assert s.snapshot().model_dump_json() == before
