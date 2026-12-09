from pathlib import Path
import importlib
import json
import os
import stat
import subprocess

import httpx
import pytest
from fastapi.testclient import TestClient
from portal.app import Settings, create_app
from scripts.wait_qdrant import wait_ready

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('reader', ['config', 'db'])
@pytest.mark.parametrize('uid,mode,symlink,allowed', [(0, 0o600, False, True), (1000, 0o600, False, True), (1001, 0o600, False, False), (0, 0o640, False, False), (0, 0o600, True, False), (1001, 0o600, True, False)])
def test_private_readers_support_root_but_retain_exact_mode_and_no_symlinks(tmp_path, monkeypatch, reader, uid, mode, symlink, allowed):
    monkeypatch.syspath_prepend(str(ROOT / 'apps/grafos'))
    monkeypatch.delenv('GRAPH_DATASET_FILE', raising=False)
    module = importlib.import_module('app.config' if reader == 'config' else 'anita_graph.db')
    secret = tmp_path / 'own-test-secret'
    secret.write_text('neo4j/' + 'fictitious-for-test-only')
    secret.chmod(mode)
    target = secret
    if symlink:
        target = tmp_path / 'link'
        target.symlink_to(secret)
    original_lstat = Path.lstat
    def host_owner(path, *args, **kwargs):
        info = original_lstat(path, *args, **kwargs)
        if path in (target, secret):
            values = list(info)
            values[4] = 1000  # Host-owned bind mount, without chown or real secrets.
            return os.stat_result(values)
        return info
    monkeypatch.setattr(Path, 'lstat', host_owner)
    monkeypatch.setattr(module.os, 'getuid', lambda: uid)
    if reader == 'db':
        monkeypatch.setattr(module, 'AUTH_FILE', target)
        read = module.credentials
    else:
        read = lambda: module.private_file(str(target))
    if allowed:
        assert read().startswith('neo4j')
    else:
        with pytest.raises(ValueError):
            read()
    assert stat.S_IMODE(original_lstat(secret).st_mode) == mode


@pytest.mark.parametrize('explicit,fallback,expected', [('configured', 'other', 'configured'), (None, 'local', 'local'), (None, None, 'synthetic')])
def test_compose_profile_precedence_without_using_or_printing_private_env(explicit, fallback, expected):
    env = {k:v for k,v in os.environ.items() if not k.startswith(('OPENAI_', 'KNOWLEDGE_', 'VECTORIAL_', 'GRAFOS_'))}
    env['KNOWLEDGE_DB_PASSWORD'] = 'fictitious-config-validation-only'
    if explicit:
        env['VECTORIAL_PROFILE'] = explicit
    if fallback:
        env['KNOWLEDGE_PROFILE'] = fallback
    result = subprocess.run(['docker', 'compose', '--env-file', '/dev/null', '--profile', 'portal', 'config', '--format', 'json'], cwd=ROOT, env=env, capture_output=True, check=True, text=True)
    config = json.loads(result.stdout)
    assert config['services']['portal']['environment']['VECTORIAL_PROFILE'] == expected


@pytest.mark.parametrize('engine,port', [('vectorial', 18083), ('grafos', 18085)])
def test_configured_docker_bridge_keeps_destination_and_uses_loopback_host_for_both_paths(engine, port):
    calls = []
    def handler(request):
        calls.append(request)
        # Other engine may be checked too; only inspect configured bridge.
        return httpx.Response(200, json={'ready': True})
    settings = Settings(**{engine + '_url': f'http://host.docker.internal:{port}'})
    app = create_app(settings, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    with TestClient(app) as client:
        assert client.get('/api/services').status_code == 200
        assert client.post(f'/api/{engine}/query', json={'question': 'Fictitious test'}, headers={'Host': 'localhost:18100'}).status_code == 200
    bridge = [call for call in calls if call.url.host == 'host.docker.internal']
    assert [call.url.path for call in bridge] == ['/ready', '/v1/query']
    assert all(call.url.port == port for call in bridge)
    assert all(call.headers['host'] == f'127.0.0.1:{port}' for call in bridge)
    other = [call for call in calls if call.url.host != 'host.docker.internal']
    assert all(call.headers['host'] != f'127.0.0.1:{port}' for call in other)


class Clock:
    value = 0
    def now(self):
        return self.value
    def sleep(self, seconds):
        self.value += seconds


def test_qdrant_waits_for_http_readiness_after_initial_connection_and_http_failures():
    calls = []
    clock = Clock()
    def handler(request):
        calls.append(request)
        assert request.url == 'http://qdrant:6333/readyz'
        if len(calls) == 1:
            raise httpx.ConnectError('not started', request=request)
        return httpx.Response(503 if len(calls) == 2 else 200)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        wait_ready('http://qdrant:6333', timeout=1, client=client, clock=clock.now, sleep=clock.sleep)
    assert len(calls) == 3
    assert clock.value == 0.5


def test_qdrant_readiness_deadline_is_bounded():
    calls = []
    clock = Clock()
    def handler(request):
        calls.append(request)
        return httpx.Response(503)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(TimeoutError, match='dentro del plazo'):
            wait_ready('http://qdrant:6333', timeout=0.6, client=client, clock=clock.now, sleep=clock.sleep)
    assert clock.value == 0.6
    assert len(calls) == 3


def test_compose_qdrant_wait_is_before_import_and_profiles_remain_independent():
    env = {k:v for k,v in os.environ.items() if not k.startswith(('OPENAI_', 'KNOWLEDGE_', 'VECTORIAL_', 'GRAFOS_'))}
    env['KNOWLEDGE_DB_PASSWORD'] = 'fictitious-config-validation-only'
    profiles = {}
    for profile in ['vectorial', 'grafos']:
        result = subprocess.run(['docker', 'compose', '--env-file', '/dev/null', '--profile', profile, 'config', '--format', 'json'], cwd=ROOT, env=env, capture_output=True, check=True, text=True)
        profiles[profile] = json.loads(result.stdout)['services']
    assert set(profiles['vectorial']) == {'portal', 'postgres', 'qdrant', 'vectorial-import', 'vectorial'}
    assert set(profiles['grafos']) == {'portal', 'neo4j', 'grafos-import', 'grafos'}
    assert profiles['vectorial']['vectorial-import']['command'] == ['python', 'wait_qdrant.py', 'python', '-m', 'anita.cli', 'publish', 'fixtures/demo']
