"""Carga únicamente el .env propio explícito, sin exportar valores a salida."""
from pathlib import Path
from urllib.parse import quote
import os
import stat

ROOT = Path(__file__).resolve().parents[1]


def configure():
    path = ROOT / '.env'
    if path.exists():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) != 0o600 or info.st_uid != os.getuid():
            raise RuntimeError('.env requiere archivo propio regular 0600')
        for line in path.read_text().splitlines():
            if line.strip() and not line.startswith('#'):
                name, value = line.split('=', 1)
                os.environ.setdefault(name.strip(), value.strip())
    password = os.environ.get('KNOWLEDGE_DB_PASSWORD', '')
    if password:
        os.environ.setdefault('KNOWLEDGE_DSN', f'postgresql://anita:{quote(password, safe="")}@127.0.0.1:55440/conocimiento')
    os.environ.setdefault('QDRANT_URL', 'http://127.0.0.1:16340')
    os.environ.setdefault('GRAPH_AUTH_FILE', str(ROOT / '.secrets/neo4j_auth'))
    return ROOT
