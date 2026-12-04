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

# Models before the source, so code changes do not re-download them. The names must match
# the LG_RAG_EMBEDDING_MODEL / LG_RAG_RERANKER_MODEL defaults; the int8 reranker is the
# quantised file of the same repo, registered as in infrastructure/embeddings.py.
RUN /opt/venv/bin/python -c "from fastembed import TextEmbedding; from fastembed.common.model_description import ModelSource; from fastembed.rerank.cross_encoder import TextCrossEncoder; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/opt/models'); TextCrossEncoder.add_custom_model('Xenova/ms-marco-MiniLM-L-6-v2-int8', sources=ModelSource(hf='Xenova/ms-marco-MiniLM-L-6-v2'), model_file='onnx/model_quantized.onnx', size_in_gb=0.03); TextCrossEncoder('Xenova/ms-marco-MiniLM-L-6-v2-int8', cache_dir='/opt/models')"  && chown -R nobody /opt/models

COPY backend/packages packages
COPY backend/apps apps
COPY backend/corpus corpus
COPY backend/evals evals
COPY backend/scripts scripts
RUN uv sync --frozen --no-default-groups --group rag


USER nobody
