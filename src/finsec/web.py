"""Single-operator educational browser client. No external dependencies or model proxy.
Local mode binds loopback. LAN mode requires an explicit IPv4 bind, TLS and credentials.
"""
from argparse import ArgumentParser
from base64 import b64encode
from getpass import getpass
from hashlib import sha256
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from socket import timeout as SocketTimeout
from ssl import SSLContext, PROTOCOL_TLS_SERVER, TLSVersion, SSLError
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore, Event, Lock, Thread
from urllib.parse import urlsplit
import json
import secrets

from finsec.analysis.registry import CONDITIONS, DESCRIPTIONS, RULES
from finsec.application.service import CaseService
from finsec.domain.errors import DomainError
from finsec.domain.types import money
from finsec.presentation.facts import label as fact_label, format_fact
from finsec.presentation.names import participant_name, participant_names
from finsec.llm.backend import LoopbackBackend
from finsec.llm.context import build, display, validate
from finsec.persistence.codec import MAX_JSON_BYTES
from finsec.synthetic.generator import GeneratorSpec
from finsec.ingestion.csv_reader import MAX_BYTES

ASSETS = {'/': ('index.html','text/html; charset=utf-8'), '/app.css': ('app.css','text/css; charset=utf-8'), '/app.js': ('app.js','text/javascript; charset=utf-8')}
ERROR = {'MODEL_TIMEOUT':'Модель не завершила ответ за отведённое время.', 'MODEL_UNAVAILABLE':'Локальная модель недоступна.', 'MODEL_RUNTIME_ERROR':'Модель отклонила запрос. Проверьте журнал сервера.', 'INVALID_RESPONSE':'Ответ модели не прошёл проверку структуры или ссылок.', 'MODEL_CANCELLED':'Генерация отменена.', 'CONTEXT_LIMIT':'Слишком большой контекст. Сузьте материалы.', 'MODEL_BUSY':'Модель обрабатывает запрос другого пользователя. Повторите после завершения.'}


def wire(value):
    """Keep monetary integers exact even in JavaScript."""
    if isinstance(value, dict):
        return {k: str(v) if k.endswith('_minor') and type(v) is int else wire(v) for k,v in value.items()}
    if isinstance(value, list): return [wire(x) for x in value]
    return value



# Choose the most useful verified metrics for each event, independent of model prose.
KEY_METRICS = {
    'R-01': ('current_amount', 'history_median', 'current_to_median'),
    'R-02': ('window_count', 'window_sum', 'window_span'),
    'R-03': ('incoming_amount', 'outgoing_amount', 'elapsed'),
    'R-04': ('cycle_length', 'first_amount', 'cycle_span'),
    'R-05': ('current_count', 'baseline_median', 'current_to_baseline'),
    'R-07': ('window_count', 'single_amount', 'window_span'),
}


def finding_metrics(f, catalog):
    by_method = {x.method: x for x in catalog if x.fact_id in f.fact_ids}
    rows = []
    for key in KEY_METRICS[f.rule_id]:
        x = by_method.get(key)
        if x is None:
            continue
        value, unit = format_fact(x)
        rows.append({'label': fact_label(x), 'value': value, 'unit': unit, 'fact_id': x.fact_id})
    return rows


def conclusion_view(case):
    if not case.selection or case.selection.status!='confirmed' or not case.analysis:
        return None
    try: evidence=build(case)
    except DomainError: return None
    d=evidence.data
    result={'scope':{'findings':len(evidence.findings),'operations':len(d['selected_operations']),
            'omitted_findings':d['omissions']['findings'],'omitted_operations':d['omissions']['operations'],
            'partial_findings':d['scope_summary']['partial_findings_outside_context']},
            'limitations':d['limitations'],'sections':[],'facts':[],'findings':[]}
    if case.conclusion.status!='valid':return result
    p=validate(case.conclusion.payload,evidence)
    for name,items in [('Ключевой вывод',[p.summary]),('Объяснения признаков',p.explanations),
        ('Рабочие гипотезы',p.hypotheses),('Альтернативные версии',p.alternatives),
        ('Недостающие сведения',p.missing_information),('План дальнейшей проверки',p.recommendations),
        ('Дополнительные ограничения',p.limitations)]:
        if items:
            result['sections'].append({'title':name,'items':[x.model_dump(mode='json') for x in items]})
    for ref,f in evidence.facts.items():
        val,unit=format_fact(f)
        result['facts'].append({'ref':ref,'label':fact_label(f),'value':val,'unit':unit,'id':f.fact_id,'operations':f.source_tx_ids})
    result['findings']=[{'ref':ref,'rule':f.rule_id,'label':DESCRIPTIONS[f.rule_id], 'id':f.finding_id,'operations':f.transaction_ids, 'metrics':finding_metrics(f, evidence.facts.values())} for ref,f in evidence.findings.items()]
    return result

def state_of(service):
    try: c = service.snapshot()
    except DomainError: return {'case': None, 'rules': [], 'findings': [], 'views': {}}
    a = c.analysis
    result = {'case': {'id': c.case_id, 'title': c.title, 'description': c.description},
              'rules': [{'id':r.rule_id,'enabled':r.enabled,'label':DESCRIPTIONS[r.rule_id], 'condition':CONDITIONS[r.rule_id]} for r in c.rules],
              'analysis':None,'findings':[], 'facts':{}, 'views':{},
              'selection':c.selection.model_dump(mode='json') if c.selection else None,
              'conclusion':{'status':c.conclusion.status,'error':c.conclusion.error_code,'message':ERROR.get(c.conclusion.error_code,c.conclusion.error_code), 'elapsed_ms':c.conclusion.elapsed_ms, 'attempts':c.conclusion.attempt_count, 'text':display(c) if c.conclusion.status=='valid' else '', 'structured':conclusion_view(c)},
              'notices':list(service.open_notices)}
    if c.dataset:
        ts=c.dataset.transactions
        result['case'].update(count=len(ts), total=money(sum(t.amount_minor for t in ts)), start=min(t.timestamp for t in ts), end=max(t.timestamp for t in ts))
        for scope in ('dataset','selection'):
            if scope=='selection' and not (c.selection and c.selection.status=='confirmed'): continue
            v=service.get_views(scope)
            graph = v.graph.model_dump(mode='json')
            for node in graph['nodes']:
                node['display_name'] = participant_name(node['display_name'])
            participants = [p.model_dump(mode='json') for p in v.participants]
            for card in participants:
                card['name_variants'] = participant_names(card['name_variants'])
            result['views'][scope]=wire({'graph':graph, 'participants':participants, 'timeline':[t.model_dump(mode='json') for t in v.timeline]})
    if a:
        result['analysis']=wire({'status':a.status,'summary':a.summary.model_dump(mode='json'), 'runs':[{'id':r.rule_id,'status':r.status,'count':len(r.findings),'insufficient':r.insufficient_history_count} for r in a.rule_runs], 'limitations':list(dict.fromkeys([x.message for x in a.limitations]+[x.message for r in a.rule_runs for x in r.limitations]))})
        result['findings']=[f.model_dump(mode='json') for r in a.rule_runs for f in r.findings]
        result['facts']={f.fact_id:dict(zip(('value','unit'),format_fact(f)), method=fact_label(f), ids=f.source_tx_ids) for f in a.facts}
    return result


class Workspace:
    def __init__(self, service):
        self.service=service; self.lock=Lock(); self.busy=False; self.cancel=Event(); self.state=state_of(service); self.error=None; self.job=''; self.revision=0
    def read(self):
        with self.lock: return {'busy':self.busy,'job':self.job,'error':self.error,'revision':self.revision,'data':self.state}
    def start(self, action, body):
        with self.lock:
            if self.busy: raise DomainError('BUSY','Операция уже выполняется')
            self.busy=True; self.job=action; self.error=None; self.cancel=Event()
        def run():
            error=None
            try: self.apply(action,body)
            except DomainError as exc: error={'code':exc.code,'message':exc.message_ru,'record':exc.record_no}
            except (TypeError,ValueError,KeyError): error={'code':'BAD_FIELD','message':'Некорректные параметры операции'}
            except Exception: error={'code':'INTERNAL','message':'Не удалось выполнить операцию'}
            try: snapshot=state_of(self.service)
            except Exception:
                snapshot={'case':None,'rules':[],'findings':[],'views':{}}
                error={'code':'INTERNAL','message':'Не удалось обновить представление дела'}
            with self.lock:
                self.state=snapshot; self.error=error; self.busy=False; self.revision+=1
        Thread(target=run,daemon=True).start()
    def apply(self,action,body):
        s=self.service
        if action in ('import','open'):
            with TemporaryDirectory(prefix='finsec-upload-') as d:
                p=Path(d)/('data.csv' if action=='import' else 'case.json'); p.write_bytes(body)
                if action=='import':
                    try:s.snapshot()
                    except DomainError:s.new_case('Импортированные операции')
                    s.import_csv(p)
                else:s.open_case(p)
            return
        payload=json.loads(body or b'{}')
        if not isinstance(payload,dict): raise ValueError
        if action=='demo':s.open_demo()
        elif action=='new':s.new_case(payload['title'],payload.get('description',''))
        elif action=='generate':
            spec=GeneratorSpec(payload['size'],payload['seed'])
            try:s.snapshot()
            except DomainError:s.new_case('Синтетическое расследование')
            s.generate_dataset(spec)
        elif action=='analyze':
            ids=payload['rules']
            if not isinstance(ids,list) or any(type(x) is not str for x in ids) or not set(ids)<=set(RULES):raise ValueError
            s.set_enabled_rules(ids);s.run_analysis(cancel=self.cancel)
        elif action=='propose':
            ids=payload.get('seeds')
            if ids is not None and (not isinstance(ids,list) or any(type(x) is not str for x in ids)):raise ValueError
            s.propose_materials(ids)
        elif action=='confirm':
            ids=payload['ids']
            if not isinstance(ids,list) or len(ids)>10000 or any(type(x) is not str for x in ids):raise ValueError
            s.confirm_materials(ids)
        elif action=='llm':s.generate_conclusion(self.cancel)
        else:raise ValueError
    def download(self,kind):
        with self.lock:
            if self.busy: raise DomainError('BUSY','Сначала завершите операцию')
            with TemporaryDirectory(prefix='finsec-export-') as d:
                p=Path(d)/('case.json' if kind=='json' else 'report.html')
                (self.service.save_case if kind=='json' else self.service.export_html)(p)
                return p.read_bytes()


class SerialBackend:
    """One CPU-bound model request at a time; users retain separate case state."""
    def __init__(self, backend):
        self.backend=backend; self.lock=Lock()
    def request(self, *args, **kwargs):
        if not self.lock.acquire(False):
            raise DomainError('MODEL_BUSY','Модель занята другим запросом')
        try: return self.backend.request(*args, **kwargs)
        finally: self.lock.release()


class Server(ThreadingHTTPServer):
    daemon_threads=True
    def __init__(self, address, workspace, origin, password=None, *, accounts=None):
        self.workspace=workspace; self.origin=origin; self.host_header=urlsplit(origin).netloc; self.slots=BoundedSemaphore(12)
        self.csrf=secrets.token_urlsafe(32); self.tls_context=None
        self.accounts=[]
        if password and accounts: raise ValueError('Specify one credential mode')
        if password: accounts={'analyst':(password,workspace)}
        for name,(secret,own_workspace) in (accounts or {}).items():
            credential=('Basic '+b64encode((name+':'+secret).encode()).decode()).encode()
            self.accounts.append((sha256(credential).digest(),own_workspace,secrets.token_urlsafe(32),name))
        if not self.accounts and not IPv4Address(address[0]).is_loopback:
            raise ValueError('Remote access requires accounts')
        super().__init__(address,Handler)
    def get_request(self):
        sock,addr=super().get_request();sock.settimeout(15);return sock,addr
    def process_request(self,request,client_address):
        if not self.slots.acquire(False): self.shutdown_request(request);return
        try: super().process_request(request,client_address)
        except BaseException: self.slots.release();raise
    def process_request_thread(self,request,client_address):
        try:
            if self.tls_context:
                try: request=self.tls_context.wrap_socket(request,server_side=True)
                except (SSLError,OSError): self.shutdown_request(request);return
            super().process_request_thread(request,client_address)
        finally:self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version='Finsec/0.1'; sys_version=''
    def log_message(self,*args): pass # no case data, URLs, credentials or client addresses in logs
    def send(self,status,data=b'',mime='application/json; charset=utf-8',extra=None):
        self.send_response(status);self.send_header('Content-Type',mime);self.send_header('Content-Length',str(len(data)))
        self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.send_header('Referrer-Policy','no-referrer');self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header('Connection','close')
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.end_headers(); self.wfile.write(data);self.close_connection=True
    def js(self,status,value):self.send(status,json.dumps(value,ensure_ascii=False,allow_nan=False).encode())
    def allowed(self,write=False):
        if self.headers.get('Host')!=self.server.host_header:
            self.js(403,{'message':'Недопустимый адрес сервера'});return False
        self.workspace=self.server.workspace; self.csrf=self.server.csrf; self.account='local'
        if self.server.accounts:
            credential=sha256(self.headers.get('Authorization','').encode()).digest()
            match=next((x for x in self.server.accounts if compare_digest(x[0],credential)),None)
            if match is None:
                self.send(401,b'Authentication required', 'text/plain',{'WWW-Authenticate':'Basic realm="Finsec", charset="UTF-8"'});return False
            _,self.workspace,self.csrf,self.account=match
        if write and (self.headers.get('Origin')!=self.server.origin or not compare_digest(self.headers.get('X-Finsec-CSRF',''),self.csrf)):
            self.js(403,{'message':'Запрос не из интерфейса Finsec'});return False
        return True
    def do_GET(self):
        if not self.allowed():return
        try:
            if self.path in ASSETS:
                name,mime=ASSETS[self.path];self.send(200,files('finsec').joinpath('web_assets',name).read_bytes(),mime)
            elif self.path=='/api/state':self.js(200,{**self.workspace.read(),'csrf':self.csrf,'account':self.account})
            elif self.path=='/api/status':
                w=self.workspace
                with w.lock: data={'busy':w.busy,'job':w.job,'revision':w.revision,'error':w.error}
                self.js(200,data)
            elif self.path in ('/export/json','/export/html'):
                kind=self.path.rsplit('/',1)[1];data=self.workspace.download(kind)
                self.send(200,data,'application/octet-stream',{'Content-Disposition':f'attachment; filename="finsec.{kind}"'})
            else:self.js(404,{'message':'Не найдено'})
        except DomainError as exc:self.js(409,{'message':exc.message_ru,'code':exc.code})
        except (BrokenPipeError,ConnectionResetError,SocketTimeout):pass
    def do_POST(self):
        if not self.allowed(True):return
        if self.headers.get('Transfer-Encoding') or len(self.headers.get_all('Content-Length',[]))!=1:
            self.js(400,{'message':'Требуется размер запроса'});return
        action=self.path.removeprefix('/api/')
        if self.path!='/api/'+action or action not in {'new','demo','import','open','generate','analyze','propose','confirm','llm','cancel'}:
            self.js(404,{'message':'Не найдено'});return
        limit=MAX_BYTES if action=='import' else MAX_JSON_BYTES if action=='open' else 1_000_000
        try:
            n=int(self.headers['Content-Length'])
            if not 0<=n<=limit:self.js(413,{'message':'Файл или запрос слишком велик'});return
            expected='application/octet-stream' if action in ('import','open') else 'application/json'
            if self.headers.get_content_type()!=expected:self.js(415,{'message':'Недопустимый формат запроса'});return
            body=self.rfile.read(n)
            if len(body)!=n: self.js(400,{'message':'Неполный запрос'});return
            if action=='cancel':self.workspace.cancel.set();self.js(200,{'ok':True});return
            self.workspace.start(action,body);self.js(202,{'ok':True})
        except DomainError as exc:self.js(409,{'message':exc.message_ru,'code':exc.code})
        except (ValueError,SocketTimeout):self.js(400,{'message':'Некорректный запрос'})


def main():
    p=ArgumentParser(description=__doc__);p.add_argument('--bind',default='127.0.0.1');p.add_argument('--port',type=int,default=8443);p.add_argument('--origin');p.add_argument('--cert');p.add_argument('--key');p.add_argument('--llm-port',type=int,default=8080);p.add_argument('--llm-timeout',type=int,default=240)
    a=p.parse_args()
    try: ip=IPv4Address(a.bind)
    except ValueError:p.error('Требуется конкретный IPv4')
    if not (ip.is_loopback or any(ip in IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16'))):p.error('Только конкретный локальный адрес, не 0.0.0.0')
    if not 1<=a.port<=65535 or not 1<=a.llm_port<=65535 or not 1<=a.llm_timeout<=600:p.error('Некорректный порт/таймаут')
    remote=not ip.is_loopback
    if remote and not (a.cert and a.key and a.origin):p.error('LAN требует TLS-сертификат, ключ и точный внешний origin')
    if bool(a.cert)!=bool(a.key):p.error('Укажите оба файла TLS')
    origin=a.origin or f'{"https" if a.cert else "http"}://{ip}:{a.port}'
    u=urlsplit(origin)
    if u.scheme!=('https' if a.cert else 'http') or not u.hostname or u.path or u.query or u.fragment or u.username or u.password:p.error('Некорректный origin')
    if not remote and origin!=f'{u.scheme}://{ip}:{a.port}':p.error('В локальном режиме origin должен совпадать с адресом сервера')
    backend=SerialBackend(LoopbackBackend(a.llm_port,a.llm_timeout))
    def workspace(): return Workspace(CaseService(backend=backend,conclusion_timeout=a.llm_timeout))
    accounts=None
    if remote:
        accounts={}
        for name in ('analyst1','analyst2'):
            password=getpass(f'Пароль {name} (минимум 16 символов): ')
            if len(password)<16:p.error('Пароль слишком короткий')
            if any(password==x[0] for x in accounts.values()):p.error('Пароли должны различаться')
            accounts[name]=(password,workspace())
    server=Server((str(ip),a.port),None if remote else workspace(),origin,accounts=accounts)
    if a.cert:
        ctx=SSLContext(PROTOCOL_TLS_SERVER);ctx.minimum_version=TLSVersion.TLSv1_2;ctx.load_cert_chain(a.cert,a.key);server.tls_context=ctx
    print(f'Finsec: {origin} | учебный сервер | Ctrl+C — выход',flush=True)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:
        for w in ([x[1] for x in server.accounts] if remote else [server.workspace]):w.cancel.set()
        server.server_close()

if __name__=='__main__':main()
