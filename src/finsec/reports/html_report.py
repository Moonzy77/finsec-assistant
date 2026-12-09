from html import escape
from finsec.domain.types import money
from finsec.investigation.views import build_views
from finsec.persistence.case_json import atomic_write
from finsec.analysis.registry import DESCRIPTIONS,CONDITIONS
from finsec.llm.context import display
from finsec.presentation.facts import label as fact_label, fact_text
from finsec.presentation.names import participant_names

def e(v): return escape(str(v),quote=True)
def table(headers,rows):
    return '<table><thead><tr>'+''.join('<th>'+e(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+e(v)+'</td>' for v in row)+'</tr>' for row in rows)+'</tbody></table>'
def render_html(case):
    parts=['<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'"><title>Финансовое расследование</title><style>body{font:15px system-ui,sans-serif;max-width:1150px;margin:32px auto;padding:0 16px;color:#17283c}h1,h2{color:#193858}table{border-collapse:collapse;width:100%;margin:12px 0 24px}td,th{border:1px solid #ccc;padding:6px;text-align:left;overflow-wrap:anywhere;white-space:pre-wrap}th{background:#e8eef5}small{color:#555}</style></head><body>', '<h1>'+e(case.title)+'</h1><p>'+e(case.case_id)+' · '+e(case.description)+'</p>', '<p>Все даты UTC.</p>']
    if case.dataset:
        d=case.dataset;txs=d.transactions
        parts+=['<h2>Источник и период</h2><p>'+e(d.source_kind)+' · SHA-256 '+e(d.source_sha256)+'</p><p>'+e(min(x.timestamp for x in txs))+' — '+e(max(x.timestamp for x in txs))+'</p>']
    else: parts.append('<p>Операции отсутствуют.</p>')
    parts.append('<h2>Настройки правил</h2>'+table(['Правило','Версия','Включено','Условия','Параметры'],[(r.rule_id+' '+DESCRIPTIONS[r.rule_id],r.version,'да' if r.enabled else 'нет',CONDITIONS[r.rule_id],r.parameters.model_dump_json()) for r in case.rules]))
    if case.analysis:
        a=case.analysis;s=a.summary
        parts+=['<h2>Факты и признаки (Python)</h2><p>Статус: '+e(a.status)+'</p>',table(['Операций','Оборот RUB','Событий','Уникальных операций с признаками','Их сумма RUB'],[(s.transaction_count,money(s.total_minor),s.finding_count,s.flagged_transaction_count,money(s.flagged_minor))]),table(['Правило','Статус','Проверено','Недостаточно истории','Событий'],[(r.rule_id,r.status,r.evaluated_count,r.insufficient_history_count,len(r.findings)) for r in a.rule_runs]),'<h3>Ограничения</h3><ul>'+''.join('<li>'+e(x.code)+' — '+e(x.message)+'</li>' for x in a.limitations)+'</ul>']
        findings=[f for r in a.rule_runs for f in r.findings]
        parts.append(table(['Признак','Правило','Операции','Приоритет / основание','Факты'],[(f.finding_id,f.rule_id,', '.join(f.transaction_ids),f.priority+' / '+f.priority_reason,', '.join(f.fact_ids)) for f in findings]))
        parts.append(table(['ID факта','Показатель','Значение','Источник'],[(f.fact_id,fact_label(f),fact_text(f),', '.join(f.source_tx_ids)) for f in a.facts]))
    else: parts.append('<h2>Анализ отсутствует</h2><p>Необходимо выполнить анализ.</p>')
    if case.dataset:
        scope='selection' if case.selection and case.selection.status=='confirmed' else 'dataset'
        v=build_views(case,scope)
        parts+=['<h2>Материалы и связи</h2><p>Область: '+e(scope)+' · операций: '+e(v.scope_transaction_count)+' · полных событий: '+e(len(v.full_findings))+' · частичных: '+e(len(v.partial_findings))+'</p>',table(['Отправитель','Получатель','Количество','Сумма RUB','Операции','Признаки'],[(x.sender_id,x.receiver_id,x.count,money(x.total_minor),', '.join(x.tx_ids),', '.join(x.finding_ids)) for x in v.graph.edges]),'<h2>Карточки участников</h2>',table(['ID','Варианты имени','Входящие (шт./RUB)','Исходящие (шт./RUB)','Контрагенты'],[(x.participant_id,', '.join(participant_names(x.name_variants)),f'{x.in_count} / {money(x.in_minor)}',f'{x.out_count} / {money(x.out_minor)}',', '.join(x.counterparties)) for x in v.participants]),'<h2>Хронология</h2>',table(['ID','UTC','Отправитель','Получатель','RUB','Назначение'],[(x.transaction_id,x.timestamp,x.sender_id,x.receiver_id,money(x.amount_minor),x.description) for x in v.timeline])]
    parts.append('<h2>Интерпретация LLM</h2>')
    if case.conclusion.status=='valid':
        parts.append('<pre style="white-space:pre-wrap;overflow-wrap:anywhere">'+e(display(case))+'</pre>')
    else:
        status=case.conclusion.error_code or case.conclusion.status
        parts.append('<p>Актуальное заключение отсутствует. Статус: '+e(status)+'</p>')
    parts.append('</body></html>')
    return ''.join(parts).encode('utf-8')

def export_html(case,path): atomic_write(path,render_html(case))
