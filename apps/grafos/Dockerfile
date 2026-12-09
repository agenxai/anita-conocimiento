FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.9.13
COPY apps/grafos/pyproject.toml apps/grafos/uv.lock ./
RUN uv sync --frozen --no-dev
COPY apps/grafos/app ./app
COPY apps/grafos/anita_graph ./anita_graph
COPY apps/grafos/fixtures ./fixtures
COPY scripts/prepare_graph.py ./prepare_graph.py
ENV PATH="/workspace/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1
CMD ["uvicorn", "app.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "18102", "--no-access-log"]
