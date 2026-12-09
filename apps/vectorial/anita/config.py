"""Configuración del laboratorio portable; no descubre archivos privados."""
import os
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
DSN = os.getenv("KNOWLEDGE_DSN", "postgresql://anita@127.0.0.1:55440/conocimiento")
QDRANT_URL = os.getenv("QDRANT_URL", "http://127.0.0.1:16340")
PROFILE = os.getenv("KNOWLEDGE_PROFILE", "synthetic")
EMBED_MODEL = "text-embedding-3-small"
DIMENSION = 1536
MODEL = "gpt-5.4"
PLAN_MODEL = MODEL
REVIEW_MODEL = MODEL
JUDGE_MODEL = MODEL
def api_key():
    value = os.getenv("OPENAI_API_KEY", "")
    if not value:
        raise RuntimeError("OPENAI_API_KEY requerida en el entorno de este aplicativo")
    return value
def model_options(model=None):
    return {"reasoning": {"effort": "low"}}
