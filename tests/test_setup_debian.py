import hashlib
import importlib.util
import io
from pathlib import Path
import tarfile
from unittest.mock import patch
import pytest

spec = importlib.util.spec_from_file_location('setup_debian', Path(__file__).parents[1] / 'scripts/setup_debian.py')
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


def test_fetch_reuses_verified_file(tmp_path):
    p = tmp_path / 'qwen.gguf'; p.write_bytes(b'fixture')
    with patch.object(setup.subprocess, 'run') as command:
        assert setup.fetch(tmp_path, p.name, hashlib.sha256(b'fixture').hexdigest(), 'https://example.invalid') == p
        command.assert_not_called()


def test_fetch_rejects_bad_hash(tmp_path):
    def fake(args, **kw):
        Path(args[args.index('--output') + 1]).write_bytes(b'bad')
    with patch.object(setup.subprocess, 'run', side_effect=fake):
        with pytest.raises(RuntimeError, match='SHA-256 mismatch'):
            setup.fetch(tmp_path, 'qwen.gguf', '0'*64, 'https://example.invalid')
    assert not (tmp_path/'qwen.gguf').exists()
    assert not list(tmp_path.iterdir())


def make_archive(path, name='llama-b13069/llama-server'):
    with tarfile.open(path, 'w:gz') as f:
        b=b'#!/bin/sh\nexit 0\n'; t=tarfile.TarInfo(name); t.mode=0o755; t.size=len(b)
        f.addfile(t, io.BytesIO(b))


def test_install_runtime_and_reuse(tmp_path):
    p=tmp_path/'llama.tar.gz'; make_archive(p)
    exe=setup.install_runtime(tmp_path,p)
    assert exe.is_file() and exe.stat().st_mode & 0o111
    assert setup.install_runtime(tmp_path,p)==exe
    exe.write_text('changed')
    with pytest.raises(RuntimeError, match='Existing runtime differs'):
        setup.install_runtime(tmp_path,p)


def test_archive_traversal_rejected(tmp_path):
    p=tmp_path/'llama.tar.gz'; make_archive(p,'../llama-server')
    with pytest.raises(tarfile.FilterError): setup.install_runtime(tmp_path,p)


def test_model_lock_has_pinned_hashes():
    lock=Path(setup.__file__).with_name('model.lock')
    rows=[line.split('|') for line in lock.read_text().splitlines() if line and not line.startswith('#')]
    assert {r[0] for r in rows}=={'qwen.gguf','llama.tar.gz'}
    for _,h,url in rows:
        assert len(h)==64 and int(h,16)>0 and url.startswith('https://')
