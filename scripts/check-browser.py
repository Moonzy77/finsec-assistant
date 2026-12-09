import threading, json, urllib.request, urllib.error, re, sys, os
from pathlib import Path
from playwright.sync_api import sync_playwright
from finsec.web import Server,Workspace,CaseService
from test_llm_local import Double, compact_reply, envelope
from finsec.llm.backend import decode
class CompactDouble(Double):
 def request(self,e,**kw): return decode(envelope(compact_reply(e)),e,compact_only=True)
root=Path('src/finsec/web_assets')
out=Path(os.environ.get('FINSEC_SCREENSHOTS','browser-results'));out.mkdir(parents=True,exist_ok=True)
server=Server(('127.0.0.1',0),Workspace(CaseService(backend=CompactDouble())), 'http://127.0.0.1:0')
origin=f'http://127.0.0.1:{server.server_port}';server.origin=origin;server.host_header=origin.split('//')[1]
threading.Thread(target=server.serve_forever,daemon=True).start()
def transport(path,opts):
 assert path.startswith('/api/') or path.startswith('/export/')
 headers={**opts.get('headers',{}),'Origin':origin};raw=opts.get('body'); body=raw.encode() if isinstance(raw,str) else bytes(raw) if raw is not None else None
 req=urllib.request.Request(origin+path,data=body,headers=headers,method=opts.get('method','GET'))
 try:
  with urllib.request.urlopen(req,timeout=20) as r:return {'status':r.status,'body':r.read().decode()}
 except urllib.error.HTTPError as ex:return {'status':ex.code,'body':ex.read().decode()}
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get('CHROMIUM','/usr/bin/chromium'),headless=True,args=['--no-sandbox']);page=b.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);errors=[];page.on('pageerror',lambda e: errors.append(str(e)));page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
 # Test direct HTTP first, use a test-only in-process transport if browser networking is restricted.
 try:
  page.goto(origin,timeout=4000);page.get_by_text('Сервер Finsec подключён').wait_for(timeout=4000); mode='direct HTTP'
 except Exception:
  page.close();page=b.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('console',lambda m:errors.append(m.text) if m.type=='error' else None)
  page.expose_function('testTransport',transport);page.set_content(re.sub(r'<link[^>]*>|<script[^>]*></script>','', (root/'index.html').read_text()));page.add_style_tag(path=str(root/'app.css'))
  page.evaluate("() => {window.fetch=async (path,options={})=>{const opts={...options};if(opts.body instanceof File)opts.body=Array.from(new Uint8Array(await opts.body.arrayBuffer()));const r=await window.testTransport(path,opts);return {ok:r.status>=200&&r.status<300,status:r.status,json:async()=>JSON.parse(r.body)}};}")
  page.add_script_tag(path=str(root/'app.js'));page.get_by_text('Сервер Finsec подключён').wait_for(timeout=10000);mode='test transport'
 print('mode',mode,flush=True)
 def nav(name):
  el=page.locator(f'[data-page="{name}"]');el.evaluate('(el)=>{const d=el.closest("details");if(d)d.open=true}');el.click()
 def idle():page.wait_for_function("document.querySelector('#cancel').hidden && document.querySelector('#serverstatus').textContent==='Сервер Finsec подключён'",timeout=30000)
 page.get_by_role('button',name='Демо FIN-001',exact=True).click();page.get_by_text('FIN-001 · Демонстрационное расследование').wait_for(timeout=20000);idle()
 page.get_by_role('button',name='Запустить анализ',exact=True).click();page.get_by_role('button',name='Предложить по всем').wait_for(timeout=30000);idle()
 nav('overview');page.get_by_role('heading',name='Операции с признаками риска').wait_for();page.screenshot(path=str(out/'Finsec-dev1-overview.png'),full_page=True)
 nav('graph');page.locator('svg .node').first.wait_for();print('graph nodes/edges',page.locator('svg .node').count(),page.locator('svg .edge').count(),flush=True);assert page.locator('svg .node').count()==552;assert page.locator('svg .edge').count()==956;assert 'Перетаскивание' not in page.locator('#work').inner_text();page.screenshot(path=str(out/'Finsec-dev1-graph-full.png'))
 page.locator('svg .node').first.click();assert page.locator('svg .node.selected').count()==1;page.get_by_role('button',name='Фокус на участнике').click();page.screenshot(path=str(out/'Finsec-dev1-graph.png'));page.get_by_role('checkbox',name='Подписи узлов').check();assert page.locator('svg text').count()>0
 nav('timeline');page.locator('select').nth(1).select_option('high');assert page.locator('tbody tr').count()>0;assert all('Высокий' in x for x in page.locator('tbody tr').all_text_contents())
 page.locator('#theme').click();assert page.locator('html.light').count()==1;page.screenshot(path=str(out/'Finsec-dev1-light.png'));page.locator('#theme').click()
 nav('findings');page.get_by_role('button',name='Предложить по всем').click();page.get_by_role('button',name='Подтвердить материалы').wait_for();idle();page.wait_for_function("document.querySelector('textarea').value.length>10")
 page.get_by_role('button',name='Снять выбор').click();assert not page.get_by_role('button',name='Подтвердить материалы').is_enabled();page.get_by_role('button',name='Выбрать предложенные').click();assert page.get_by_role('button',name='Подтвердить материалы').is_enabled();page.screenshot(path=str(out/'Finsec-dev1-materials.png'));page.get_by_role('button',name='Подтвердить материалы').click();idle();page.get_by_role('button',name='Запросить LLM').click();page.get_by_text('Заключение готово').wait_for(timeout=30000);idle();nav('report');page.get_by_role('heading',name='Аналитическое заключение').wait_for();assert page.locator('.llm-item strong').count()>0;page.screenshot(path=str(out/'Finsec-dev1-report.png'),full_page=True)
 page.get_by_text('Раскрыть основания анализа',exact=True).click();facts=page.locator('#work details.panel').last.locator('tbody').last
 assert facts.locator('tr').count()>0; assert not re.search(r'\b(?:edge amount|отношение|текст|коп\.)\b',facts.inner_text(),re.I)
 print('Formatted fact rows:',facts.locator('tr').count(),flush=True)
 page.screenshot(path=str(out/'Finsec-dev1-facts.png'),full_page=True)
 nav('export');
 for ext in ('json','html'):
  with urllib.request.urlopen(origin+'/export/'+ext) as r:assert len(r.read())>100
 nav('findings');page.locator('tbody tr').first.click();assert not re.search(r'[FK]-[0-9a-f]{64}',page.locator('#modal-body').inner_text());page.locator('#modal-close').click();nav('cases');page.get_by_role('button',name='Новое дело').wait_for();assert not errors,errors
 print('PASS: demo, analysis, overview, graph, selection, labels, priority filter, light theme, materials, model double, report, JSON/HTML exports, cases; JS errors:',errors,flush=True);b.close()
server.shutdown();server.server_close()
