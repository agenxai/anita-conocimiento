import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from portal.app import Question, Settings, adapt, create_app


def app_with(handler, settings=None):
    return TestClient(create_app(settings or Settings(), httpx.AsyncClient(transport=httpx.MockTransport(handler))))


@pytest.mark.parametrize('engine', ['vectorial', 'grafos'])
def test_dispatch_is_exclusive_and_native_bytes_survive(engine):
    calls = []
    raw = b'{"status":"partial", "custom_native_field": [1, 2], "evidence":[]}'
    def handler(request):
        calls.append(request)
        return httpx.Response(409, content=raw, headers={'content-type': 'application/json'})
    with app_with(handler) as client:
        response = client.post(f'/api/{engine}/query', json={'question': 'Pregunta ficticia', 'context': 'Contexto declarado'})
        assert response.status_code == 409
        assert response.content == raw
        assert response.headers['x-anita-engine'] == engine
        assert len(calls) == 1
        assert calls[0].url.port == (18101 if engine == 'vectorial' else 18102)
        payload = json.loads(calls[0].content)
        if engine == 'vectorial':
            assert payload == {'question': 'Pregunta ficticia', 'profile': 'synthetic', 'channel': 'text', 'operation': 'auto', 'context': {}, 'history': [{'role': 'user', 'content': 'Contexto declarado'}]}
        else:
            assert payload == {'question': 'Pregunta ficticia', 'context': 'Contexto declarado'}


@pytest.mark.parametrize('engine', ['vectorial', 'grafos'])
@pytest.mark.parametrize('failure,code,detail', [(httpx.ReadTimeout, 504, 'backend_timeout'), (httpx.ConnectError, 502, 'backend_unavailable')])
def test_dependency_error_has_engine_and_never_falls_back(engine, failure, code, detail):
    calls = []
    def handler(request):
        calls.append(request.url)
        raise failure('private internal URL must not leak', request=request)
    with app_with(handler) as client:
        response = client.post(f'/api/{engine}/query', json={'question': 'Pregunta'})
        assert response.status_code == code
        assert response.json() == {'detail': detail, 'engine': engine}
        assert len(calls) == 1
        assert 'private' not in response.text


def test_readiness_is_independent():
    def handler(request):
        if request.url.port == 18101:
            return httpx.Response(200, json={'status': 'ready', 'knowledge_version': 'demo-only'})
        raise httpx.ConnectError('no graph', request=request)
    with app_with(handler) as client:
        status = client.get('/api/services').json()
        assert status['vectorial']['available'] is True
        assert status['grafos']['available'] is False
        assert status['vectorial']['native']['knowledge_version'] == 'demo-only'


def test_preview_matches_actual_payload_and_configured_profile():
    received = []
    def handler(request):
        received.append(json.loads(request.content))
        return httpx.Response(200, json={'status': 'answered'})
    with app_with(handler, Settings(vectorial_profile='local_authorized')) as client:
        body = {'question': 'Pregunta', 'context': 'Una declaración'}
        preview = client.post('/api/vectorial/request', json=body).json()
        client.post('/api/vectorial/query', json=body)
        assert preview['body'] == received[0]
        assert received[0]['profile'] == 'local_authorized'


@pytest.mark.parametrize('body', [{'question': ' '}, {'question': 'a', 'target_url': 'http://example.com'}, {'question': 9}, {'question': 'x' * 3001}, {'question': 'a', 'context': 'x' * 6001}])
def test_invalid_input_never_contacts_any_backend(body):
    def handler(request):
        raise AssertionError('No dispatch permitted')
    with app_with(handler) as client:
        assert client.post('/api/grafos/query', json=body).status_code == 422


def test_context_limit_is_explicit_and_not_truncated():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json={})
    with app_with(handler) as client:
        body = {'question': 'Pregunta', 'context': 'x' * 1501}
        assert client.post('/api/vectorial/request', json=body).status_code == 422
        assert client.post('/api/vectorial/query', json=body).status_code == 422
        assert not calls
        assert client.post('/api/grafos/query', json=body).status_code == 200
        assert json.loads(calls[0].content)['context'] == body['context']


def test_security_body_bounds_and_unknown_engine():
    with app_with(lambda r: httpx.Response(200, json={})) as client:
        assert client.post('/api/other/query', json={'question': 'x'}).status_code == 422
        assert client.post('/api/grafos/query', content='{}').status_code == 415
        assert client.post('/api/grafos/query', content='x' * 40001, headers={'content-type': 'application/json'}).status_code == 413
        assert client.post('/api/grafos/query', json={'question': 'x'}, headers={'origin': 'https://external.example'}).status_code == 403
        assert client.get('/', headers={'host': 'external.example'}).status_code == 403
        assert client.get('/').headers['cache-control'] == 'no-store'
        assert "frame-ancestors 'none'" in client.get('/').headers['content-security-policy']


def test_response_bound_and_redirect_are_not_followed():
    with app_with(lambda r: httpx.Response(200, content=b'x' * 2_000_001)) as client:
        assert client.post('/api/grafos/query', json={'question': 'x'}).status_code == 502
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(307, headers={'location': 'http://untrusted.example'})
    with app_with(handler) as client:
        assert client.post('/api/grafos/query', json={'question': 'x'}).status_code == 307
        assert len(calls) == 1


@pytest.mark.parametrize('url', ['https://example.com', 'http://127.0.0.1:18101/v1/query', 'http://user:password@127.0.0.1:18101', 'http://127.0.0.1:18101?url=other', 'http://example.com'])
def test_operator_destination_must_be_local_and_plain(url):
    with pytest.raises(ValueError):
        Settings(vectorial_url=url)


def test_static_assets_are_real_files_and_no_font_binaries():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    with app_with(lambda r: httpx.Response(200, json={})) as client:
        for file in ['bios.png', 'agenx.svg', 'qypher.png']:
            response = client.get('/static/assets/' + file)
            assert response.status_code == 200 and len(response.content) > 200
        assert client.get('/static/../.env').status_code == 404
    assert not list((root / 'web').rglob('*.woff*'))
