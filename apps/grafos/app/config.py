"""Configuración explícita; no busca ni carga archivos .env."""
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse
import hashlib
import os
import stat

ROOT = Path(__file__).resolve().parents[1]
from anita_graph.model import load_dataset, project
DATASET_FILE = Path(os.environ.get("GRAPH_DATASET_FILE", str(ROOT / "fixtures/demo/dataset.json"))).resolve()
_expected = project(load_dataset(DATASET_FILE), DATASET_FILE.parent)
NAMESPACE = _expected["namespace"]
DATASET_HASH = _expected["dataset_sha256"]
INVENTORY = {"nodes": len(_expected["nodes"]), "relationships": len(_expected["relationships"])}
del _expected
INDEX_NAME = "anita_api_faq_text_v1"
MODEL = "gpt-5.4-mini-2026-03-17"


def private_file(path: str) -> str:
    file = Path(path)
    info = file.lstat()
    if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or (os.getuid() != 0 and info.st_uid != os.getuid()):
        raise ValueError("Se requiere archivo privado regular propio modo 0600")
    return file.read_text().strip()


def build_id() -> str:
    digest = hashlib.sha256()
    for path in sorted([*ROOT.glob("app/**/*.py"), *ROOT.glob("app/prompts/*"), ROOT / "app/console.html", ROOT / "uv.lock"]):
        if path.is_file():
            digest.update(str(path.relative_to(ROOT)).encode() + b"\0" + path.read_bytes())
    return digest.hexdigest()


@dataclass(frozen=True)
class Settings:
    graph_url: str = "http://127.0.0.1:17480/db/neo4j/tx/commit"
    graph_auth_file: str = ""
    openai_key: str = field(default="", repr=False)
    model: str = MODEL
    effort: str = "none"
    provider_timeout: float = 15.0
    graph_timeout: float = 3.0
    total_timeout: float = 20.0
    capacity: int = 4

    def __post_init__(self):
        url = urlparse(self.graph_url)
        if url.scheme != "http" or url.hostname not in {"127.0.0.1", "localhost", "::1", "neo4j"} or url.username or url.password:
            raise ValueError("Neo4j requiere HTTP loopback o servicio neo4j, sin credenciales en URL")
        if self.model != MODEL or self.effort not in {"none", "low"}:
            raise ValueError("Modelo fijado; esfuerzo none/low explícito")
        if not (0 < self.provider_timeout <= 15 and 0 < self.graph_timeout <= 3 and 0 < self.total_timeout <= 20 and 1 <= self.capacity <= 16):
            raise ValueError("Límites fuera del contrato operativo")

    @classmethod
    def from_env(cls):
        key = os.environ.get("OPENAI_API_KEY", "")
        own_file = os.environ.get("OPENAI_API_KEY_FILE", "")
        if own_file:
            path = Path(own_file).resolve()
            if not path.is_relative_to(ROOT):
                raise ValueError("OPENAI_API_KEY_FILE debe pertenecer a este proyecto")
            if not key:
                key = private_file(str(path))
        return cls(graph_url=os.environ.get("GRAPH_URL", cls.graph_url), graph_auth_file=os.environ.get("GRAPH_AUTH_FILE", ""), openai_key=key, effort=os.environ.get("PLANNER_EFFORT", "none"), capacity=int(os.environ.get("QUERY_CAPACITY", "4")))

    def graph_auth(self):
        if not self.graph_auth_file:
            raise ValueError("GRAPH_AUTH_FILE explícito requerido")
        value = private_file(self.graph_auth_file)
        if not value.startswith("neo4j/") or len(value.split("/", 1)[1]) < 16:
            raise ValueError("Credencial Neo4j inválida")
        return tuple(value.split("/", 1))
