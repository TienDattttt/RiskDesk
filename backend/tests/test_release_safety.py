"""Exercise operator safety failures without a Production connection or real credential."""
import importlib.util
import os
from pathlib import Path
import secrets
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
OPERATORS = sorted([
    *ROOT.glob('deploy/release/*.py'),
    *ROOT.glob('deploy/staging/*.py'),
    ROOT / 'backend/tests/otp_mail_capture.py',
])
OPERATORS = [path for path in OPERATORS if 'if not __debug__:' in path.read_text(encoding='utf-8-sig')]


@pytest.mark.parametrize('path', OPERATORS, ids=lambda path: str(path.relative_to(ROOT)))
def test_optimized_operator_invocation_fails_before_imports_or_side_effects(path):
    result = subprocess.run([sys.executable, '-O', str(path)], capture_output=True, text=True)
    assert result.returncode != 0
    assert 'Operational safety checks require Python without -O' in result.stderr


def secret_entry():
    spec = importlib.util.spec_from_file_location('release_secret_entry', ROOT / 'deploy/release/configure_smtp_secret.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_secret_entry_rejects_redirected_input_before_prompt_or_file_creation(tmp_path, monkeypatch):
    module = secret_entry()
    target = tmp_path / 'not-created' / 'credential'
    monkeypatch.setattr(sys, 'argv', ['entry', '--secret-file', str(target)])
    monkeypatch.setattr(sys.stdin, 'isatty', lambda: False)
    monkeypatch.setattr(module.getpass, 'getpass', lambda *args: pytest.fail('Must not prompt'))
    with pytest.raises(SystemExit):
        module.main()
    assert not target.parent.exists()


def test_secret_entry_refuses_echo_fallback_without_saving(tmp_path, monkeypatch):
    module = secret_entry()
    target = tmp_path / 'credential'
    monkeypatch.setattr(sys, 'argv', ['entry', '--secret-file', str(target)])
    monkeypatch.setattr(sys.stdin, 'isatty', lambda: True)
    monkeypatch.setattr(sys.stderr, 'isatty', lambda: True)
    monkeypatch.setattr(module, 'validate_destination', lambda path: path)
    def no_hidden_input(*args):
        raise module.getpass.GetPassWarning('No hidden input')
    monkeypatch.setattr(module.getpass, 'getpass', no_hidden_input)
    with pytest.raises(SystemExit):
        module.main()
    assert not target.exists()


def test_secret_entry_rejects_symlink_checkout_and_loose_parent(tmp_path):
    module = secret_entry()
    private = tmp_path / 'private'
    private.mkdir(mode=0o700)
    assert module.validate_destination(private / 'new') == private / 'new'
    private.chmod(0o755)
    with pytest.raises(ValueError, match='0700'):
        module.validate_destination(private / 'new')
    private.chmod(0o700)
    alias = tmp_path / 'alias'
    alias.symlink_to(private, target_is_directory=True)
    with pytest.raises(ValueError, match='Symlink'):
        module.validate_destination(alias / 'new')
    (private / '.git').mkdir()
    with pytest.raises(ValueError, match='source checkouts'):
        module.validate_destination(private / 'new')


def test_secret_entry_creates_only_new_owner_private_file(tmp_path, monkeypatch):
    module = secret_entry()
    target = tmp_path / 'credential'
    value = secrets.token_hex(8)
    monkeypatch.setattr(sys, 'argv', ['entry', '--secret-file', str(target)])
    monkeypatch.setattr(sys.stdin, 'isatty', lambda: True)
    monkeypatch.setattr(sys.stderr, 'isatty', lambda: True)
    monkeypatch.setattr(module.getpass, 'getpass', lambda *args: value)
    module.main()
    assert target.read_text().strip() == value
    assert target.stat().st_mode & 0o077 == 0
    monkeypatch.setattr(module.getpass, 'getpass', lambda *args: pytest.fail('Must not overwrite'))
    with pytest.raises(SystemExit):
        module.main()
    assert target.read_text().strip() == value


def test_runtime_extraction_requires_new_real_private_directory(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'deploy/release'))
    import download_runtime
    outside=tmp_path / 'outside'
    outside.mkdir(mode=0o700)
    destination=tmp_path / 'runtime'
    destination.symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match='Symlink'):
        download_runtime.create_extraction_root(tmp_path)
    assert list(outside.iterdir()) == []
    destination.unlink()
    assert download_runtime.create_extraction_root(tmp_path) == destination
    assert destination.stat().st_mode & 0o077 == 0
    with pytest.raises(FileExistsError):
        download_runtime.create_extraction_root(tmp_path)


@pytest.mark.parametrize('image,url', [
    ('unrelated@sha256:' + 'a' * 64, 'https://api-52-77-1-54.sslip.io/ready'),
    ('riskdesk-backend:' + '2' * 40, 'https://api-52-77-1-54.sslip.io/ready'),
    ('riskdesk-backend:' + '1' * 40, ''),
    ('riskdesk-backend:' + '1' * 40, 'https://unrelated.invalid/ready'),
])
def test_upgrade_rejects_unbound_image_or_readiness_before_docker(tmp_path, image, url):
    marker = tmp_path / 'docker-invoked'
    docker = tmp_path / 'docker'
    docker.write_text('#!/bin/sh\ntouch "$DOCKER_MARKER"\nexit 99\n')
    docker.chmod(0o700)
    config = tmp_path / 'config'
    config.write_text('')
    env = {**os.environ, 'PATH': str(tmp_path) + os.pathsep + os.environ['PATH'],
           'DOCKER_MARKER': str(marker), 'RELEASE_SHA': '1' * 40,
           'APPROVED_RELEASE_SHA': '1' * 40, 'RELEASE_BACKEND_IMAGE': image,
           'RELEASE_ENV_FILE': str(config), 'RELEASE_COMPOSE_ENV_FILE': str(config),
           'RELEASE_API_READY_URL': url, 'BACKUP_RESTORE_VERIFIED': 'true',
           'WRITES_FROZEN_AND_QUEUE_DRAINED': 'true'}
    result = subprocess.run(['bash', str(ROOT / 'deploy/release/upgrade.sh'), '--apply'],
                            env=env, capture_output=True, text=True)
    assert result.returncode != 0
    assert not marker.exists()
