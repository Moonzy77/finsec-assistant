import importlib.machinery, importlib.util, unittest
from unittest.mock import patch, MagicMock
from pathlib import Path
from http.client import HTTPConnection
from threading import Thread
from base64 import b64encode
import json
loader=importlib.machinery.SourceFileLoader('launch',str(Path(__file__).with_name('LAUNCH.PY')))
spec=importlib.util.spec_from_loader('launch',loader); L=importlib.util.module_from_spec(spec);loader.exec_module(L)
class LaunchTests(unittest.TestCase):
 def test_origin(self):
  self.assertEqual(L.public_origin('https://finsec.example/'),'https://finsec.example')
  for x in ('http://a.example','https://a.example/path','https://user:a@b.example','https://a.example:8080','https://a.example?x=1','https://a.example/#a'):
   with self.subTest(x=x), self.assertRaises(ValueError): L.public_origin(x)
 def test_private_address(self):
  self.assertEqual(L.private_address('10.20.30.1'),'10.20.30.1')
  for value in ('0.0.0.0','127.0.0.1','203.0.113.1','not-an-ip','169.254.1.1'):
   with self.subTest(value=value), self.assertRaises(ValueError): L.private_address(value)
 def test_model_flags(self):
  cmd=L.model_command();self.assertEqual(cmd[cmd.index('--host')+1],'127.0.0.1');self.assertIn('--offline',cmd)
 def test_isolation(self):
  with patch.object(L.subprocess,'check_output',side_effect=['','']):L.check_isolation()
  with patch.object(L.subprocess,'check_output',side_effect=['','default via ::1']):
   with self.assertRaises(RuntimeError):L.check_isolation()
 def test_reuse_ready(self):
  with patch.object(L,'port_open',return_value=True),patch.object(L,'healthy',return_value=True),patch.object(L.subprocess,'Popen') as p:
   self.assertIsNone(L.start_model());p.assert_not_called()
 def test_reject_occupied(self):
  with patch.object(L,'port_open',return_value=True),patch.object(L,'healthy',return_value=False):
   with self.assertRaises(RuntimeError):L.start_model()
 def test_own_model_stop(self):
  p=MagicMock();p.poll.return_value=None;L.stop_model(p);p.terminate.assert_called_once();p.wait.assert_called_once_with(timeout=10)
 def test_distinct_passwords(self):
  with patch.object(L,'getpass',side_effect=['short','a'*16,'a'*16,'b'*16]):
   self.assertEqual(L.credentials(),{'analyst1':'a'*16,'analyst2':'b'*16})
 def test_allow_only_configured_host(self):
  C=L.tunnel_class(object,'10.20.30.1');self.assertTrue(C().verify_request(None,('10.20.30.1',1)));self.assertFalse(C().verify_request(None,('10.20.30.2',1)))
 def test_tunnel_real_http(self):
  from finsec.web import Server,Workspace,CaseService
  origin='https://finsec.example'
  if True:
   s=L.tunnel_class(Server,'127.0.0.1')(('127.0.0.1',0),None,origin,accounts={x:(x+'-test-password',Workspace(CaseService())) for x in ('analyst1','analyst2')})
   t=Thread(target=s.serve_forever,daemon=True);t.start()
   def request(path,user=None,host='finsec.example',body=None,csrf=None,origin=origin):
    h={'Host':host}
    if user:h['Authorization']='Basic '+b64encode(f'{user}:{user}-test-password'.encode()).decode()
    if body is not None:h.update({'Content-Type':'application/json','Origin':origin,'X-Finsec-CSRF':csrf or ''})
    c=HTTPConnection('127.0.0.1',s.server_port,timeout=5)
    try:
     c.request('POST' if body is not None else 'GET',path,json.dumps(body) if body is not None else None,h);r=c.getresponse();return r.status,r.read()
    finally:c.close()
   try:
    self.assertEqual(request('/')[0],401);self.assertEqual(request('/','analyst1',host='wrong.example')[0],403)
    a=json.loads(request('/api/state','analyst1')[1]);b=json.loads(request('/api/state','analyst2')[1]);self.assertNotEqual(a['csrf'],b['csrf'])
    self.assertEqual(request('/api/new','analyst1',body={'title':'test'},csrf=b['csrf'])[0],403)
    self.assertEqual(request('/api/new','analyst1',body={'title':'test'},csrf=a['csrf'],origin='http://finsec.example')[0],403)
    self.assertEqual(request('/api/new','analyst1',body={'title':'test'},csrf=a['csrf'])[0],202)
    self.assertIsNone(json.loads(request('/api/state','analyst2')[1])['data']['case'])
   finally:s.shutdown();s.server_close();t.join(2)
if __name__=='__main__':unittest.main(verbosity=2)
