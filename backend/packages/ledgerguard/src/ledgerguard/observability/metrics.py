"""Application metrics and hot-path stage timing (M6).

Instruments come from the global OpenTelemetry meter/tracer. They are proxies until
``configure_telemetry`` installs real providers, and no-ops when telemetry is off
(unit tests, CI), so callers never check whether telemetry is enabled.

Exported through the collector with the ``ledgerguard_`` namespace, e.g.
``ledgerguard_decisions_total`` and ``ledgerguard_decision_stage_duration_milliseconds``.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager

from opentelemetry import metrics, trace

_meter = metrics.get_meter("ledgerguard")
_tracer = trace.get_tracer("ledgerguard")

decisions_total = _meter.create_counter(
    "decisions", description="Risk decisions made on the hot path"
)
decision_stage_duration = _meter.create_histogram(
    "decision_stage_duration",
    unit="ms",
    description="Time spent in each stage of POST /v1/transactions",
)
redis_fallback_total = _meter.create_counter(
    "redis_fallback",
    description="Redis calls that failed and fell back (velocity -> Postgres, rate limit -> open)",
)
llm_tokens_total = _meter.create_counter("llm_tokens", description="LLM tokens billed")
llm_cost_usd_total = _meter.create_counter(
    "llm_cost_usd", description="LLM spend recorded in the llm_usage ledger"
)
llm_calls_total = _meter.create_counter(
    "llm_calls", description="Investigation LLM calls by outcome"
)
webhook_attempts_total = _meter.create_counter(
    "webhook_delivery_attempts", description="Webhook delivery attempts by outcome"
)
dlq_messages_total = _meter.create_counter(
    "dlq_messages", description="Events sent to the dead-letter topic"
)


@contextmanager
def stage(name: str) -> Iterator[None]:
    """Child span + duration histogram for one hot-path stage."""
    start = time.perf_counter()
    with _tracer.start_as_current_span(f"decision.{name}"):
        try:
            yield
        finally:
            decision_stage_duration.record((time.perf_counter() - start) * 1000.0, {"stage": name})
