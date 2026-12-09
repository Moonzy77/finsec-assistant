"""Finsec Assistant dev1 launcher. No network downloads."""
import argparse
import os
import signal
import socket
import subprocess
import sys
import time
from getpass import getpass
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import build_opener, ProxyHandler
import json
import logging

APP = Path(os.environ.get('FINSEC_APP_ROOT', Path(__file__).resolve().parents[2])).resolve()
PILOT = Path(os.environ.get('FINSEC_PILOT_ROOT', Path.home() / '.local/share/finsec-assistant-dev1')).resolve()
RUNTIME = PILOT / 'runtime/llama-b13069/llama-server'
MODEL = PILOT / 'qwen.gguf'
LOG = Path(os.environ.get('FINSEC_LOG_ROOT', PILOT / 'logs')) / 'model.log'
MODEL_PORT = 8080
WEB_PORT = 8888


def public_origin(value):
    value = value.strip().rstrip('/')
    u = urlsplit(value)
    if (u.scheme != 'https' or not u.hostname or u.username or u.password
            or u.path or u.query or u.fragment or u.port is not None
            or u.netloc != u.hostname):
        raise ValueError('Enter the exact HTTPS URL from fxTunnel, without path or port.')
    return value


def model_command():
    cmd = [str(RUNTIME), '-m', str(MODEL), '--host', '127.0.0.1', '--port', '8080',
            '-c', '8192', '-t', '4', '-ngl', '0', '--offline', '--parallel', '1']
    # Detect optional flags on the actual installed binary, not a guessed version.
    if RUNTIME.is_file():
        try:
            help_text = subprocess.run([str(RUNTIME), '--help'], cwd=RUNTIME.parent,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=15).stdout
            if '--reasoning-budget' in help_text: cmd += ['--reasoning-budget', '0']
            if '--chat-template-kwargs' in help_text: cmd += ['--chat-template-kwargs', '{"enable_thinking":false}']
        except (OSError, subprocess.TimeoutExpired):
            print('Optional thinking flags could not be inspected; using request-level setting.', flush=True)
    return cmd


def port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=.5):
            return True
    except OSError:
        return False


def healthy():
    try:
        with build_opener(ProxyHandler({})).open('http://127.0.0.1:8080/health', timeout=2) as r:
            return r.status == 200 and json.load(r).get('status') == 'ok'
    except (OSError, ValueError):
        return False


def check_isolation():
    for flag in ('-4', '-6'):
        routes = subprocess.check_output(['ip', flag, 'route', 'show', 'default'], text=True)
        if routes.strip():
            raise RuntimeError('Default network route detected; disable NAT/bridged networking first.')


def check_files():
    if not RUNTIME.is_file() or not os.access(RUNTIME, os.X_OK) or not MODEL.is_file():
        raise RuntimeError('Model or runtime not found. Run bash setup.sh first.')


def start_model():
    if port_open('127.0.0.1', MODEL_PORT):
        if not healthy():
            raise RuntimeError('Port 8080 already occupied; stop the old server or wait for model loading.')
        print('Existing healthy model endpoint reused; it will not be stopped by this launcher.', flush=True)
        return None
    check_files()
    LOG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as log:
        p = subprocess.Popen(model_command(), cwd=RUNTIME.parent, stdout=log, stderr=subprocess.STDOUT,
                             start_new_session=True)
    try:
        print(f'Loading Qwen. Model log: {LOG}', flush=True)
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            if p.poll() is not None:
                raise RuntimeError(f'Qwen exited ({p.returncode}). See {LOG}')
            if healthy():
                print('Qwen ready.', flush=True)
                return p
            time.sleep(2)
        raise RuntimeError(f'Qwen health check timed out. See {LOG}')
    except BaseException:
        stop_model(p)
        raise


def stop_model(p):
    if p is not None and p.poll() is None:
        p.terminate()
        try: p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill(); p.wait()


def private_address(value):
    address = IPv4Address(value.strip())
    networks = tuple(IPv4Network(n) for n in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))
    if not any(address in n for n in networks):
        raise ValueError('Enter an IPv4 address from your private host-only network.')
    return str(address)


def tunnel_class(base, host):
    class TunnelServer(base):
        def verify_request(self, request, client_address):
            return client_address[0] == host
    return TunnelServer


def credentials():
    passwords = {}
    for user in ('analyst1', 'analyst2'):
        while True:
            password = getpass(f'Password {user} (16+ characters): ')
            if len(password) >= 16 and password not in passwords.values():
                passwords[user] = password
                break
            print('Use a different password, at least 16 characters.')
    return passwords


def tunnel_server(origin, passwords, host, guest):
    from finsec.web import Server, SerialBackend, LoopbackBackend, Workspace, CaseService
    backend = SerialBackend(LoopbackBackend(MODEL_PORT, 240))
    accounts = {name:(password, Workspace(CaseService(backend=backend, conclusion_timeout=240)))
                for name,password in passwords.items()}
    server = tunnel_class(Server, host)((guest, WEB_PORT), None, origin, accounts=accounts)
    print(f'FINSEC READY: {origin}\nOrigin server: {guest}:{WEB_PORT} (HTTP, host-only)\nCtrl+C stops Finsec.', flush=True)
    try: server.serve_forever()
    finally:
        for account in server.accounts: account[1].cancel.set()
        server.server_close()


def main():
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    LOG.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(LOG.parent/'finsec.log', os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW,0o600)
    handler=logging.StreamHandler(os.fdopen(fd,'a',encoding='utf-8'));handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(message)s'));logging.getLogger().addHandler(handler)
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', nargs='?', choices=['tunnel','local','model','tunnel-web','local-web','smoke','evaluate'])
    args=parser.parse_args()
    mode=args.mode
    if not mode:
        print('1. Qwen + Finsec (fxTunnel)\n2. Qwen + Finsec (Debian browser only)\n3. Qwen only\n4. Finsec tunnel only (Qwen already running)\n5. Finsec local only (Qwen already running)\n6. Qwen quick test (100 operations, seed 123)\n7. Full local LLM experiment (30 cases, may take a long time)')
        mode={'1':'tunnel','2':'local','3':'model','4':'tunnel-web','5':'local-web','6':'smoke','7':'evaluate'}.get(input('Choose 1-7: ').strip())
        if not mode: raise RuntimeError('Unknown mode.')
    check_isolation()
    if mode=='model':
        check_files()
        if port_open('127.0.0.1',MODEL_PORT): raise RuntimeError('Port 8080 already occupied.')
        os.chdir(RUNTIME.parent); os.execv(str(RUNTIME), model_command())
    if not (APP/'src/finsec/web.py').is_file(): raise RuntimeError('Install Finsec Assistant first.')
    os.chdir(APP); sys.path.insert(0,str(APP/'src'))
    import finsec.web as web
    if mode.startswith('tunnel'):
        guest = private_address(input('Debian host-only IPv4 address: '))
        host = private_address(input('Host computer host-only IPv4 address: '))
        if guest == host: raise ValueError('Host and guest addresses must be different.')
        with socket.socket() as test: test.bind((guest,WEB_PORT))
        origin=public_origin(input('Public HTTPS URL from fxTunnel: '))
        print('Synthetic data ONLY. Public TLS terminates at fxTunnel; private hop is HTTP.\nUse HTTPS only; verify redirect and authorization before sharing.')
        passwords=credentials()
    elif mode.startswith('local'):
        with socket.socket() as test: test.bind(('127.0.0.1',8443))
    model=None
    try:
        if not mode.endswith('-web'): model=start_model()
        elif not healthy(): raise RuntimeError('Qwen is not ready on port 8080. Choose mode 1 or 2.')
        if mode.startswith('tunnel'): tunnel_server(origin,passwords,host,guest)
        elif mode in ('smoke','evaluate'):
            import runpy
            sys.argv=['run_llm_experiment.py'] + (['--smoke'] if mode=='smoke' else [])
            runpy.run_path(str(APP/'evaluation/run_llm_experiment.py'),run_name='__main__')
        else:
            sys.argv=['finsec.web','--llm-port','8080','--llm-timeout','240']
            web.main()
    finally: stop_model(model)


if __name__=='__main__':
    try: main()
    except KeyboardInterrupt: print('\nStopped.')
    except (OSError,RuntimeError,ValueError) as e:
        print(f'ERROR: {e}',file=sys.stderr);sys.exit(1)
