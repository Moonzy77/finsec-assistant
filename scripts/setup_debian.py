"""Download the locked model and runtime artifacts, checking their locked SHA-256 hashes."""
import argparse
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def fetch(root, name, expected, url):
    target = root / name
    if target.is_file() and digest(target) == expected:
        print(f'{name}: SHA-256 OK (cached)', flush=True)
        return target
    with tempfile.TemporaryDirectory(prefix='.download-', dir=root) as tmp:
        stage = Path(tmp) / name
        subprocess.run(['curl', '--proto', '=https', '--proto-redir', '=https',
                        '--fail', '--location', '--retry', '2', '--connect-timeout', '30',
                        '--output', str(stage), url], check=True)
        if digest(stage) != expected:
            raise RuntimeError(f'{name}: SHA-256 mismatch; download not installed.')
        os.replace(stage, target)
    print(f'{name}: SHA-256 OK', flush=True)
    return target


def install_runtime(root, archive):
    destination = root / 'runtime' / 'llama-b13069'
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.runtime-', dir=destination.parent) as tmp:
        stage = Path(tmp) / 'unpacked'
        stage.mkdir()
        with tarfile.open(archive, 'r:gz') as tar:
            tar.extractall(stage, filter='data')
        servers = [p for p in stage.rglob('llama-server') if p.is_file() and not p.is_symlink()]
        if len(servers) != 1:
            raise RuntimeError('Expected exactly one llama-server in the verified archive.')
        source = servers[0].parent
        if not os.access(servers[0], os.X_OK):
            raise RuntimeError('llama-server is not executable.')
        # Never replace an active or previously installed runtime automatically.
        if destination.exists():
            if not (destination / 'llama-server').is_file():
                raise RuntimeError(f'Incomplete runtime at {destination}; inspect before retrying.')
            for file in source.iterdir():
                if file.is_file() and not file.is_symlink():
                    existing = destination / file.name
                    if not existing.is_file() or digest(existing) != digest(file):
                        raise RuntimeError(f'Existing runtime differs: {file.name}; inspect before retrying.')
            print('Existing runtime matches archive.', flush=True)
        else:
            shutil.move(str(source), str(destination))
    return destination / 'llama-server'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    args = p.parse_args()
    root = args.root.resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = Path(__file__).with_name('model.lock')
    paths = {}
    for line in lock.read_text().splitlines():
        if not line or line.startswith('#'):
            continue
        name, sha, url = line.split('|')
        paths[name] = fetch(root, name, sha, url)
    server = install_runtime(root, paths['llama.tar.gz'])
    subprocess.run([str(server), '--version'], cwd=server.parent, check=True)
    print('Model and runtime prepared; inference has not been started.', flush=True)


if __name__ == '__main__':
    main()
