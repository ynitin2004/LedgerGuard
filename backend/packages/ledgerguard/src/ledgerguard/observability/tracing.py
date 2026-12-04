"""OpenTelemetry setup: traces and metrics exported over OTLP/HTTP to the collector.

The collector re-exports metrics on a Prometheus endpoint that Prometheus scrapes
(see docs/OBSERVABILITY.md). When ``otel_enabled`` is false nothing is exported and
the global no-op providers stay in place (unit tests and CI).
"""

from __future__ import annotations

from fastapi import FastAPI
from opentelemetry import metrics, trace
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.metrics.view import ExplicitBucketHistogramAggregation, View
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.sampling import ParentBased, TraceIdRatioBased

from ledgerguard.config import Settings

# Probes are polled often and would drown out real traffic in traces/metrics.
_EXCLUDED_URLS = "healthz,readyz"

# The SDK's default buckets (0, 5, 10, 25, 50, ...) are too coarse for a hot path whose
# p50 is ~12 ms and whose stages take well under a millisecond. Quantiles in Grafana are
# interpolated within these buckets, so they follow the boundaries chosen here.
_HTTP_BUCKETS_MS = (1, 2, 5, 8, 10, 12, 15, 20, 25, 30, 40, 50, 75, 100, 150, 250, 500, 1000, 5000)
_STAGE_BUCKETS_MS = (0.05, 0.1, 0.25, 0.5, 1, 2, 3, 5, 8, 12, 20, 35, 50, 100, 250, 1000, 5000)
_VIEWS = (
    View(
        instrument_name="http.server.duration",
        aggregation=ExplicitBucketHistogramAggregation(_HTTP_BUCKETS_MS),
    ),
    View(
        instrument_name="decision_stage_duration",
        aggregation=ExplicitBucketHistogramAggregation(_STAGE_BUCKETS_MS),
    ),
)


def configure_process_telemetry(settings: Settings, service_name: str) -> MeterProvider | None:
    """Metrics export for non-HTTP processes (workers): gauges such as consumer lag."""
    if not settings.otel_enabled:
        return None
    endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/")
    resource = Resource.create({SERVICE_NAME: service_name, "deployment.environment": settings.env})
    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics"), export_interval_millis=10_000
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[reader], views=_VIEWS)
    metrics.set_meter_provider(meter_provider)
    return meter_provider


def configure_telemetry(app: FastAPI, settings: Settings) -> None:
    if not settings.otel_enabled:
        return
    endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/")
    resource = Resource.create(
        {SERVICE_NAME: settings.service_name, "deployment.environment": settings.env}
    )

    tracer_provider = TracerProvider(
        resource=resource,
        sampler=ParentBased(TraceIdRatioBased(settings.otel_traces_sample_ratio)),
    )
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces"))
    )
    trace.set_tracer_provider(tracer_provider)

    reader = PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics"), export_interval_millis=10_000
    )
    meter_provider = MeterProvider(resource=resource, metric_readers=[reader], views=_VIEWS)
    metrics.set_meter_provider(meter_provider)

    FastAPIInstrumentor.instrument_app(
        app,
        tracer_provider=tracer_provider,
        meter_provider=meter_provider,
        excluded_urls=_EXCLUDED_URLS,
    )
