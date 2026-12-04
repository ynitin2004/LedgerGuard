# Retrieval image (M8.1, ADR-044): the app package plus the `rag` dependency group
# (fastembed / ONNX Runtime) and both models baked in, so a cold start loads them from disk
# instead of downloading. Used for latency benchmarks now and for the long-running internal
# retrieval service. The API image never includes these models. Build context: repository
# root; the image's /app mirrors backend/.
FROM ghcr.io/astral-sh/uv:0.11.29 AS uv
FROM python:3.12.10-slim-bookworm
COPY --from=uv /uv /usr/local/bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 LG_RAG_MODEL_CACHE_DIR=/opt/models
WORKDIR /app

COPY backend/pyproject.toml backend/uv.lock ./
COPY backend/packages/ledgerguard/pyproject.toml packages/ledgerguard/pyproject.toml
RUN uv sync --frozen --no-default-groups --group rag --no-install-workspace

COPY backend/packages packages
COPY backend/apps apps
COPY backend/corpus corpus
COPY backend/evals evals
COPY backend/scripts scripts
RUN uv sync --frozen --no-default-groups --group rag

# Models: the names must match LG_RAG_EMBEDDING_MODEL / LG_RAG_RERANKER_MODEL defaults.
RUN /opt/venv/bin/python -c "from fastembed import TextEmbedding; from fastembed.rerank.cross_encoder import TextCrossEncoder; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/models'); TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2', cache_dir='/opt/models'); from ledgerguard.infrastructure.embeddings import FastEmbedReranker; FastEmbedReranker('Xenova/ms-marco-MiniLM-L-6-v2-int8', '/opt/models')" \
 && chown -R nobody /opt/models


USER nobody
