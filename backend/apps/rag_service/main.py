"""Internal retrieval service (M8.1, ADR-044 step 5).

A long-running process that loads the embedding and reranker models and the dense index
once at start-up, so no query pays for loading them. Runs from the retrieval image
(``infra/rag/Dockerfile``, which has the ``rag`` dependency group); the API image never
loads models. Internal only: no auth, no published port outside the compose network. It
reads the corpus as the app role (read-only) and is never on the payment path.

    POST /v1/retrieve  {"query": "...", "k": 6}  -> ranked chunks + per-stage timings
    GET  /healthz      process alive
    GET  /readyz       models and index loaded

One search at a time (``LG_RAG_SERVICE_CONCURRENCY``): the models already use the CPU
budget, so parallel searches would only slow each other down (measured in ADR-044).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from pydantic import BaseModel, ConfigDict, Field

from apps.api.middleware import BodySizeLimitMiddleware
from apps.api.problems import install_problem_handlers
from ledgerguard import __version__
from ledgerguard.application.retrieval import Retriever
from ledgerguard.config import Settings, get_settings
from ledgerguard.infrastructure.db.engine import create_engine, create_session_factory
from ledgerguard.infrastructure.db.uow import SqlAlchemyUnitOfWorkFactory
from ledgerguard.observability.correlation import CorrelationIdMiddleware
from ledgerguard.observability.logging import configure_logging, get_logger

log = get_logger(__name__)


class RetrieveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=1, max_length=1000)
    k: int = Field(default=6, ge=1, le=20)


class RetrievedChunk(BaseModel):
    chunk_id: str
    source_key: str
    kind: str
    text: str
    score: float


class RetrieveResponse(BaseModel):
    pipeline: str
    chunks: list[RetrievedChunk]
    timings_ms: dict[str, float]


def create_app(settings: Settings | None = None, retriever: Retriever | None = None) -> FastAPI:
    """``retriever`` lets tests inject a pipeline built from fakes; when given, the lifespan
    opens no connections and loads no models."""
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_format)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.gate = asyncio.Semaphore(settings.rag_service_concurrency)
        if retriever is not None:
            app.state.retriever = retriever
            yield
            return
        from apps.worker.rag import load_retriever  # imports fastembed lazily

        started = time.perf_counter()
        engine = create_engine(settings)
        uow_factory = SqlAlchemyUnitOfWorkFactory(create_session_factory(engine))
        app.state.retriever = await load_retriever(settings, uow_factory)
        await app.state.retriever.search("warm up", 1)  # first ONNX run allocates buffers
        log.info(
            "rag_service.ready",
            pipeline=app.state.retriever.name,
            startup_ms=round((time.perf_counter() - started) * 1000, 1),
            version=__version__,
        )
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(title="LedgerGuard retrieval (internal)", version=__version__, lifespan=lifespan)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(CorrelationIdMiddleware)
    install_problem_handlers(app)

    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz(request: Request) -> dict[str, str]:
        return {"status": "ready", "pipeline": request.app.state.retriever.name}

    @app.post("/v1/retrieve")
    async def retrieve(body: RetrieveRequest, request: Request) -> RetrieveResponse:
        pipeline: Retriever = request.app.state.retriever
        timings: dict[str, float] = {}
        async with request.app.state.gate:
            start = time.perf_counter()
            hits = await pipeline.search(body.query, body.k, timings)
            timings["total"] = (time.perf_counter() - start) * 1000
        return RetrieveResponse(
            pipeline=pipeline.name,
            chunks=[
                RetrievedChunk(
                    chunk_id=h.chunk_id,
                    source_key=h.source_key,
                    kind=h.kind,
                    text=h.text,
                    score=h.score,
                )
                for h in hits
            ],
            timings_ms={k: round(v, 2) for k, v in timings.items()},
        )

    return app
