FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.9.13
COPY apps/vectorial/pyproject.toml apps/vectorial/uv.lock ./
RUN uv sync --frozen --no-dev
COPY apps/vectorial/anita ./anita
COPY apps/vectorial/fixtures ./fixtures
COPY scripts/wait_qdrant.py ./wait_qdrant.py
ENV PATH="/workspace/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
CMD ["uvicorn", "anita.service:app", "--host", "0.0.0.0", "--port", "18101", "--no-access-log"]
