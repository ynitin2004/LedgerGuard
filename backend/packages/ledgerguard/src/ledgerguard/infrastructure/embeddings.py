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
    def __init__(
        self, model: str, cache_dir: Path | None = None, threads: int | None = None
    ) -> None:
        from fastembed import TextEmbedding  # optional dependency: import lazily

        self._model_name = model
        self._model: Any = TextEmbedding(
            model, cache_dir=str(cache_dir) if cache_dir else None, threads=threads
        )

    @property
    def model(self) -> str:
        return self._model_name

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [[float(x) for x in v] for v in self._model.passage_embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        # bge models expect an instruction prefix on queries; query_embed adds it.
        return [float(x) for x in next(iter(self._model.query_embed([text])))]


# Rerankers fastembed does not list, served from an existing Hugging Face repo:
# name -> (repo, ONNX file). The int8 file is the same MiniLM-L-6 model, quantised (ADR-044).
CUSTOM_RERANKERS = {
    "Xenova/ms-marco-MiniLM-L-6-v2-int8": (
        "Xenova/ms-marco-MiniLM-L-6-v2",
        "onnx/model_quantized.onnx",
    ),
}


def _register_custom_reranker(model: str) -> None:
    from fastembed.common.model_description import ModelSource
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    if model not in CUSTOM_RERANKERS:
        return
    known = {m["model"].lower() for m in TextCrossEncoder.list_supported_models()}
    if model.lower() in known:
        return
    repo, model_file = CUSTOM_RERANKERS[model]
    TextCrossEncoder.add_custom_model(
        model, sources=ModelSource(hf=repo), model_file=model_file, size_in_gb=0.03
    )


class FastEmbedReranker:
    def __init__(
        self, model: str, cache_dir: Path | None = None, threads: int | None = None
    ) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        _register_custom_reranker(model)
        self._model_name = model
        self._model: Any = TextCrossEncoder(
            model, cache_dir=str(cache_dir) if cache_dir else None, threads=threads
        )

    @property
    def model(self) -> str:
        return self._model_name

    def score(self, query: str, texts: list[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, texts)]
