from contextlib import asynccontextmanager
from pathlib import Path
import os
from fastapi import FastAPI, Query as URLQuery
from fastapi.responses import HTMLResponse, JSONResponse
from .config import Settings
from .models import Query, Result
from .service import Service
from .planner import PlanningError
from .retrieval import GraphError


def create_app(settings=None, service=None):
    service = service or Service(settings or Settings.from_env())

    @asynccontextmanager
    async def lifespan(app):
        yield
        await service.close()

    app = FastAPI(title="Anita · evidencia documental del grafo", version="0.1.0", lifespan=lifespan)
    app.state.service = service

    @app.middleware("http")
    async def local_only(request, call_next):
        # El servidor se fija además a loopback. Evita consultas desde páginas
        # externas por DNS rebinding o formularios; no se habilita CORS.
        host = request.headers.get("host", "").split(":", 1)[0]
        origin = request.headers.get("origin")
        if host not in set(os.environ.get("API_ALLOWED_HOSTS", "127.0.0.1,localhost,testserver,grafos").split(",")):
            return JSONResponse({"detail": "loopback_only"}, status_code=403)
        if origin and origin not in {"http://127.0.0.1:18102", "http://localhost:18102"}:
            return JSONResponse({"detail": "origin_not_allowed"}, status_code=403)
        if request.url.path == "/v1/query":
            if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
                return JSONResponse({"detail": "application_json_required"}, status_code=415)
            content = bytearray()
            async for chunk in request.stream():
                content.extend(chunk)
                if len(content) > 40000:
                    return JSONResponse({"detail": "request_too_large"}, status_code=413)
            request._body = bytes(content)
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def console():
        return (Path(__file__).parent / "console.html").read_text()

    @app.get("/health")
    async def health():
        return {"ok": True, "build_id": service.build}

    @app.get("/ready")
    async def ready():
        try:
            return await service.ready()
        except (PlanningError, GraphError):
            return JSONResponse({"ready": False, "reason": "dependencies_unavailable", "build_id": service.build}, status_code=503)

    @app.post("/v1/query", response_model=Result, response_model_exclude_none=True)
    async def query(body: Query, debug: bool = URLQuery(default=False)):
        return await service.query(body, debug)

    return app
