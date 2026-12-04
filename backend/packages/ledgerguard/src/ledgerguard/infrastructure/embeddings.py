"""Local embedding and reranking models via fastembed (ONNX, CPU; ADR-041).

fastembed lives in the ``rag`` dependency group: the API image never installs it and the
hot path never imports it. Models download once into ``LG_RAG_MODEL_CACHE`` (or
fastembed's default cache). Calls are CPU-bound and synchronous; async callers wrap them
in ``asyncio.to_thread``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any


class FastEmbedEmbedder:
    def __init__(self, model: str, cache_dir: Path | None = None) -> None:
        from fastembed import TextEmbedding  # optional dependency: import lazily

        self._model_name = model
        self._model: Any = TextEmbedding(model, cache_dir=str(cache_dir) if cache_dir else None)

    @property
    def model(self) -> str:
        return self._model_name

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [[float(x) for x in v] for v in self._model.passage_embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        # bge models expect an instruction prefix on queries; query_embed adds it.
        return [float(x) for x in next(iter(self._model.query_embed([text])))]


class FastEmbedReranker:
    def __init__(self, model: str, cache_dir: Path | None = None) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self._model_name = model
        self._model: Any = TextCrossEncoder(model, cache_dir=str(cache_dir) if cache_dir else None)

    @property
    def model(self) -> str:
        return self._model_name

    def score(self, query: str, texts: list[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, texts)]
