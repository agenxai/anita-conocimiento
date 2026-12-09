"""Portal común. Sólo despacha a dos destinos fijados por el operador."""
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit
import asyncio
import os

import httpx
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, model_validator

ROOT = Path(__file__).resolve().parents[1]
Engine = Literal['vectorial', 'grafos']


class Question(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    question: str = Field(min_length=1, max_length=3000)
    context: str = Field(default='', max_length=6000)

    @model_validator(mode='after')
    def nonblank(self):
        if not self.question.strip():
            raise ValueError('Escribe una pregunta')
        return self


@dataclass(frozen=True)
class Settings:
    vectorial_url: str = 'http://127.0.0.1:18101'
    grafos_url: str = 'http://127.0.0.1:18102'
    vectorial_profile: str = 'synthetic'
    vectorial_timeout: float = 120
    grafos_timeout: float = 25

    def __post_init__(self):
        import re
        for engine in ('vectorial', 'grafos'):
            value = urlsplit(getattr(self, engine + '_url'))
            if value.scheme != 'http' or value.hostname not in {'127.0.0.1', 'localhost', '::1', 'host.docker.internal', engine} or value.username or value.password or value.path not in {'', '/'} or value.query or value.fragment:
                raise ValueError('Destino fijo requerido: HTTP loopback o nombre del servicio sin ruta/credenciales')
            if not 1 <= getattr(self, engine + '_timeout') <= 180:
                raise ValueError('Timeout fuera de rango')
        if not re.fullmatch(r'[a-z][a-z0-9_-]{0,40}', self.vectorial_profile):
            raise ValueError('Perfil vectorial inválido')

    @classmethod
    def from_env(cls):
        return cls(vectorial_url=os.getenv('VECTORIAL_URL', cls.vectorial_url), grafos_url=os.getenv('GRAFOS_URL', cls.grafos_url), vectorial_profile=os.getenv('VECTORIAL_PROFILE', 'synthetic'), vectorial_timeout=float(os.getenv('VECTORIAL_TIMEOUT', '120')), grafos_timeout=float(os.getenv('GRAFOS_TIMEOUT', '25')))


def adapt(engine: Engine, body: Question, settings: Settings):
    if engine == 'grafos':
        return body.model_dump()
    # Contexto libre como declaración del usuario, sin inventar campos tipados.
    return {'question': body.question, 'profile': settings.vectorial_profile, 'channel': 'text', 'operation': 'auto', 'context': {}, 'history': [{'role': 'user', 'content': body.context}] if body.context else []}


def create_app(settings=None, client=None):
    settings = settings or Settings.from_env()
    client = client or httpx.AsyncClient(trust_env=False, follow_redirects=False, transport=httpx.AsyncHTTPTransport(retries=0))

    @asynccontextmanager
    async def lifespan(app):
        yield
        await client.aclose()

    app = FastAPI(title='Anita · portal de conocimiento', lifespan=lifespan)
    app.state.settings = settings
    app.state.client = client

    @app.middleware('http')
    async def guard(request, call_next):
        host = request.url.hostname
        if host not in {'127.0.0.1', 'localhost', '::1', 'testserver', 'portal'}:
            return JSONResponse({'detail': 'host_not_allowed'}, status_code=403)
        origin = request.headers.get('origin')
        if origin and origin not in {'http://127.0.0.1:18100', 'http://localhost:18100', 'http://[::1]:18100'}:
            return JSONResponse({'detail': 'origin_not_allowed'}, status_code=403)
        if request.method == 'POST':
            if request.headers.get('content-type', '').split(';')[0] != 'application/json':
                return JSONResponse({'detail': 'application_json_required'}, status_code=415)
            body = bytearray()
            async for part in request.stream():
                body.extend(part)
                if len(body) > 40000:
                    return JSONResponse({'detail': 'request_too_large'}, status_code=413)
            request._body = bytes(body)
        response = await call_next(request)
        response.headers.update({'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer', 'Content-Security-Policy': "default-src 'self'; img-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"})
        return response

    def destination(engine):
        return getattr(settings, engine + '_url').rstrip('/')

    def backend_headers(engine):
        target = urlsplit(destination(engine))
        # Sólo el puente configurado necesita Host loopback; no se toma del cliente.
        return {'Host': f'127.0.0.1:{target.port or 80}'} if target.hostname == 'host.docker.internal' else {}

    @app.get('/health')
    async def health():
        return {'status': 'alive', 'component': 'portal'}

    @app.get('/api/services')
    async def services():
        async def status(engine):
            try:
                response = await client.get(destination(engine) + '/ready', headers=backend_headers(engine), timeout=15)
                return engine, {'available': response.is_success, 'http_status': response.status_code, 'native': response.json()}
            except (httpx.HTTPError, ValueError):
                return engine, {'available': False, 'http_status': None, 'error': 'service_unavailable'}
        return dict(await asyncio.gather(*(status(engine) for engine in ('vectorial', 'grafos'))))

    @app.post('/api/{engine}/request')
    async def request_preview(engine: Engine, body: Question):
        # Vectorial acepta turnos de 1500 caracteres, hasta ocho; no truncar.
        if engine == 'vectorial' and len(body.context) > 1500:
            return JSONResponse({'detail': 'El contexto vectorial admite hasta 1500 caracteres; se envía como un turno de usuario.'}, status_code=422)
        return {'engine': engine, 'method': 'POST', 'path': '/v1/query', 'body': adapt(engine, body, settings)}

    @app.post('/api/{engine}/query')
    async def query(engine: Engine, body: Question):
        if engine == 'vectorial' and len(body.context) > 1500:
            return JSONResponse({'detail': 'El contexto vectorial admite hasta 1500 caracteres; se envía como un turno de usuario.'}, status_code=422, headers={'X-Anita-Engine': engine})
        headers = {'X-Anita-Engine': engine, 'X-Anita-Contract': 'native'}
        error_headers = {**headers, 'X-Anita-Contract': 'portal-error'}
        try:
            async with client.stream('POST', destination(engine) + '/v1/query', headers=backend_headers(engine), json=adapt(engine, body, settings), timeout=getattr(settings, engine + '_timeout')) as response:
                chunks = bytearray()
                async for chunk in response.aiter_bytes():
                    chunks.extend(chunk)
                    if len(chunks) > 2_000_000:
                        return JSONResponse({'detail': 'backend_response_too_large', 'engine': engine}, status_code=502, headers=error_headers)
                # Código, JSON y campos nativos se conservan; no se genera respuesta.
                return Response(bytes(chunks), status_code=response.status_code, media_type=response.headers.get('content-type', 'application/json'), headers=headers)
        except httpx.TimeoutException:
            return JSONResponse({'detail': 'backend_timeout', 'engine': engine}, status_code=504, headers=error_headers)
        except httpx.HTTPError:
            return JSONResponse({'detail': 'backend_unavailable', 'engine': engine}, status_code=502, headers=error_headers)

    @app.get('/', include_in_schema=False)
    async def index():
        return FileResponse(ROOT / 'web/index.html')

    app.mount('/static', StaticFiles(directory=ROOT / 'web'), name='static')
    return app
