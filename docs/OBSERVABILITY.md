# Observability

> **Implemented (M0):** structured JSON logs with correlation IDs, OTel traces + HTTP metrics exported to the collector, Prometheus scraping, and a provisioned Grafana datasource.
> **Implemented (M3):** `ledgerguard_consumer_lag{consumer,topic,partition}`, `ledgerguard_outbox_backlog`, `ledgerguard_outbox_oldest_age_seconds` gauges (OTLP from the workers → collector → Prometheus); worker logs `outbox.backlog`, `consumer.retry_scheduled`, `consumer.dead_lettered`, `consumer.batch_fallback`, `consumer.duplicates_skipped`.
> **Implemented (M6):** hot-path stage spans and metrics, Jaeger as the trace backend (10 % head sampling), a provisioned Grafana dashboard, Prometheus recording rules and alerts, and counters for decisions, Redis fallbacks, DLQ, webhooks and LLM spend (ADR-039).

## Pipeline (ADR-012)
```
API/workers --OTLP/HTTP :4318--> otel-collector --:8889--> Prometheus :9090 --> Grafana :3000
                                         \--OTLP :4317--> Jaeger :16686 (traces) <-- Grafana
Redpanda :9644/public_metrics -----------------> Prometheus (rules: infra/prometheus/rules)
```
Open: Grafana http://127.0.0.1:3000 → *LedgerGuard / LedgerGuard overview*; Jaeger http://127.0.0.1:16686 (service `ledgerguard-api`); alerts http://127.0.0.1:9090/alerts.
Verified 2026-11-05: all Prometheus targets `up` (otel-collector-app-metrics, otel-collector-self, redpanda, prometheus). After traffic, Prometheus held `ledgerguard_http_server_duration_milliseconds_*`, `ledgerguard_http_server_active_requests` and `ledgerguard_http_server_response_size_bytes_*`.

## Logs
- structlog with ISO-UTC timestamps, level and bound context. `LG_LOG_FORMAT=json` for machines, `console` for local reading.
- `correlation_id` is bound per request by `CorrelationIdMiddleware` and is present on every log line in that request.
- Never log secrets, API keys, full request bodies or LLM prompts containing evidence (M4 logs prompt *version* + token counts only).

## Traces
FastAPI auto-instrumentation creates a server span per request; the correlation ID is a span attribute; `/healthz` and `/readyz` are excluded. Under it, `POST /v1/transactions` has one child span per stage: `decision.idempotency`, `decision.history`, `decision.velocity`, `decision.evaluate`, `decision.persist`, `decision.commit`, `decision.velocity_record` (M6). Traces go to **Jaeger** (in-memory, local only).

**Sampling:** parent-based, `LG_OTEL_TRACES_SAMPLE_RATIO` (default 0.1). Exporting every span cost 15–25 ms of hot-path p99 at 200 RPS (BENCHMARK.md, 2026-12-04); set 1.0 locally when you want every request in Jaeger. Metrics are not sampled.

Each decision logs `transaction.evaluated` (decision, score, reasons). Degradation logs: `velocity.redis_unavailable`, `velocity.rebuild_failed`, `velocity.record_failed`, `rate_limit.unavailable` (M2), `database.unavailable` (M6), `consumer.dependency_unavailable` (M6).

## Metrics (all exported with the `ledgerguard_` prefix)
| Metric | Type | Labels | Since |
|---|---|---|---|
| `http_server_duration_milliseconds` (+ active requests, sizes) | histogram | `http_target`, `http_method`, `http_status_code` | M0 (auto) |
| `decision_stage_duration_milliseconds` | histogram | `stage` | **M6** |
| `decisions_total` | counter | `decision`, `policy_version` | **M6** |
| `redis_fallback_total` | counter | `feature` = `velocity` / `rate_limit` | **M6** |
| `outbox_backlog`, `outbox_oldest_age_seconds` | gauge | — | M3 |
| `consumer_lag` | gauge | `consumer`, `topic`, `partition` | M3 |
| `dlq_messages_total` | counter | `consumer` | **M6** |
| `webhook_delivery_attempts_total` | counter | `outcome` = succeeded / failed / dead | **M6** |
| `llm_calls_total`, `llm_cost_usd_total`, `llm_tokens_total` | counter | `outcome`; `direction` | **M6** (spend itself is authoritative in `llm_usage`, ADR-035) |

Histogram buckets are explicit (`observability/tracing.py`): HTTP 1–5,000 ms, stages 0.05–5,000 ms. Grafana quantiles are interpolated within these buckets.

## Recording rules and alerts (`infra/prometheus/rules/ledgerguard.yml`)
| Name | Fires when | Why |
|---|---|---|
| `ledgerguard:hot_path_latency_ms:p99_5m`, `ledgerguard:decision_stage_ms:p99_5m`, `ledgerguard:consumer_lag:sum` | recording rules | autoscaling signals (ADR-029) |
| `RateLimiterFailingOpen` | any rate-limit Redis fallback in 5 min | fail-open must be visible (ADR-025) |
| `VelocityOnPostgresFallback` | > 1 fallback/s for 2 min | Redis down; slower, same answers |
| `HotPathP99High` | p99 > 150 ms for 5 min | scale the API out |
| `ConsumerLagHigh` | lag > 5,000 for 2 min | add consumer replicas (max 6) |
| `OutboxStalled` | oldest unpublished event > 60 s for 2 min | publisher or broker down |
| `EventsDeadLettered` | any DLQ message in 10 min | inspect and `replay-dlq` |
| `WebhookEndpointsDead` | a delivery reached `dead` | merchant endpoint broken |
| `LlmSpendHigh` | > $0.20 in 24 h | warns before the $0.25/day hard cap |

Alertmanager routing (pager, email) arrives with the deployment (M10); locally, alerts are visible in Prometheus and Grafana.

## Dashboard
`infra/grafana/dashboards/ledgerguard-overview.json` (provisioned, read-only): payments/s, hot-path p99, outbox backlog, LLM spend (stats); **POST /v1/transactions p50 / p93 / p97 / p99**; p99 by stage; decisions by outcome; responses by status; Redis fallbacks; outbox backlog and age; consumer lag; DLQ and webhook outcomes; LLM calls and spend. Screenshot: `docs/img/grafana-overview.png` (README).
