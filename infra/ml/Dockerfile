# Linux image for model training (scripts/train_model.py). Used where numpy cannot run
# natively, e.g. the primary Windows dev PC (ADR-021). Both parts are pinned.
FROM ghcr.io/astral-sh/uv:0.11.29 AS uv
FROM python:3.12.10-slim-bookworm
COPY --from=uv /uv /uvx /usr/local/bin/
# LightGBM (M12 challenger, ADR-048) needs the OpenMP runtime.
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*
ENV UV_PROJECT_ENVIRONMENT=/opt/venv UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
# The repo is mounted at /repo; commands run in /repo/backend (-w).
WORKDIR /repo/backend
