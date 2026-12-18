# API Specification

> **Implemented:** M0 `GET /healthz`, `GET /readyz`, correlation-ID header, OpenAPI at `/docs` and `/openapi.json`.
> M1 `POST /v1/transactions`, `GET /v1/transactions/{id}`, API-key auth, idempotency, RFC 9457 errors.
> M2 risk decision on every `POST`, `GET /v1/transactions/{id}/decisions`, rate limiting (`429`), `503` when no risk engine is available.
> M5 `/v1/investigations` (analyst JWT), `/v1/webhook-endpoints` (API key), `/v1/admin/*` (admin JWT), 413 body limit, CORS. Full request/response schemas: `/openapi.json`.
> M9 `payment` on queue items; `GET /v1/overview` and `GET /v1/risk/config` (console Overview and Rules pages, committed in M9.1).
> M14 queue fields and decision filter, overview `previous`, `GET /v1/analysts`, `GET /v1/models`, assignee and escalation checks (ADR-052).
> Endpoints under **Planned** are proposals for M11–M15, not yet code.

## Conventions
- JSON only. Every error is **RFC 9457** `application/problem+json`: `type`, `title`, `status`, `detail`, `instance`, `correlation_id` (plus `errors` on 422). `type` is `about:blank` for generic HTTP errors or a stable URN, `urn:ledgerguard:problem:<name>`. 500s never include exception text.
- `X-Correlation-ID`: optional on requests (`[A-Za-z0-9._-]{1,128}`; anything else is replaced). Always returned on responses. Bound into every log line and trace span.
- Money in requests and responses: `amount_minor` (integer > 0) + `currency` (ISO 4217, upper-cased by the server).
- Versioned under `/v1`. Pagination is cursor-based (`?cursor=&limit=`, max 100) from M5.

## Implemented

### `GET /healthz` — liveness
`200 {"status":"ok"}`. Checks no dependencies.

### `GET /readyz` — readiness
```json
{
  "status": "ready | degraded | not_ready",
  "checks": [
    {"name": "postgres", "ok": true,  "required": true,  "latency_ms": 4.4,  "detail": "revision=0001"},
    {"name": "redis",    "ok": false, "required": false, "latency_ms": 0.2,  "detail": "ConnectionError: ..."},
    {"name": "redpanda", "ok": true,  "required": false, "latency_ms": 13.8, "detail": "brokers=1"}
  ]
}
```
`200` for `ready` or `degraded`, `503` for `not_ready` (Postgres down or schema not at head). See ADR-011.

### Authentication (M1)
`X-API-Key: lg_...` on every `/v1` request. Missing, unknown and revoked keys all get the same `401` problem (`urn:ledgerguard:problem:unauthenticated`, `WWW-Authenticate: ApiKey`). Keys are created with `backend/scripts/create_api_client.py` and stored only as SHA-256 hashes.

### `POST /v1/transactions` (M1; evaluated by the risk engine since M2)
Headers: `X-API-Key`, `Idempotency-Key` (required, 1–255 printable ASCII characters, no spaces).
```json
{"merchant_id": "m_42", "merchant_category": "5411", "customer_token": "cus_abc", "amount_minor": 1250, "currency": "usd"}
```
| Field | Rule |
|---|---|
| `merchant_id`, `customer_token` | `[A-Za-z0-9_-]{1,64}`; the token is opaque, never a card number |
| `merchant_category` | 4-digit MCC (ISO 18245) |
| `amount_minor` | JSON integer, 1 to 2^63−1. Floats and numeric strings are rejected |
| `currency` | 3 letters, any case; stored upper-case |
| `device_id` (optional, M11) | opaque token `[A-Za-z0-9_-]{8,64}` |
| `ip_address` (optional, M11) | A JSON string: IPv4 or IPv6, no zone ID (`fe80::1%eth0` is a 422); stored and hashed in canonical form (`2001:db8::1`) |
| `email_sha256` (optional, M11) | SHA-256 of the normalised email, 64 lower-case hex characters. A raw email is rejected (`422`) |
| `card_fingerprint` (optional, M11) | opaque token `[A-Za-z0-9_-]{8,64}`, never a card number |

The four identifiers are synthetic in this project (ADR-047). When sent, they are part of the request identity for idempotency (a different `device_id` under the same key is a `409`) and are echoed in the response; when not sent, the request and its response are exactly as before M11.

Unknown fields are rejected.

| Status | When |
|---|---|
| `201` | Created. Body = transaction (below). A replay returns the stored `201` body plus `Idempotent-Replayed: true` |
| `401` | Missing / invalid / revoked API key |
| `409` | `urn:ledgerguard:problem:idempotency-key-reused`: same key, different body |
| `422` | `urn:ledgerguard:problem:validation-error`, including a missing or malformed `Idempotency-Key` |
| `429` | `urn:ledgerguard:problem:rate-limited`, `Retry-After: 1` (per-client requests per second) |
| `503` | `urn:ledgerguard:problem:risk-engine-unavailable`, `Retry-After: 5` (e.g. no active model). Nothing is written, so retry with the same key |
| `503` | `urn:ledgerguard:problem:database-unavailable`, `Retry-After: 1` (M6): a stalled query, an exhausted pool or a dropped connection. The transaction rolled back, so retry with the same key (any endpoint can return this) |

Response. The payment is evaluated in the same database transaction, so `status` is `evaluated` and `decision` is always set (M2). The examples below are M2 responses (`rules@1.0+model@v1`); M11 decisions carry `rules@1.1+model@v2+thresholds@1.0` and, since M12, new ones `rules@1.1+model@v2+thresholds@1.1`; and `feature_snapshot` has five more keys (`has_device`, `device_customers_30d`, `customer_devices_30d`, `device_new_for_customer`, `device_failed_24h`; all 0 without a `device_id`):
```json
{"id": "700e9dbd-…", "status": "evaluated", "merchant_id": "m_42", "merchant_category": "5411", "customer_token": "cus_abc",
 "amount_minor": 1250, "currency": "USD", "decision": "review", "risk_score": "0.35002", "reason_codes": ["VELOCITY_5M"],
 "policy_version": "rules@1.0+model@v1+thresholds@1.0", "created_at": "2026-11-16T08:20:39.249303+00:00"}
```
`risk_score` is the combined score as an exact 5-decimal string. `reason_codes` lists the rule codes that fired. A replayed response is the stored original, decision included.

### `GET /v1/transactions/{id}` (M1)
Same body as above. `404` (`urn:ledgerguard:problem:transaction-not-found`) when the id does not exist **or belongs to another client**; the two cases are indistinguishable.

### `GET /v1/transactions/{id}/decisions` (M2)
Decision history for one transaction, oldest first. Decisions are never modified: an analyst override (M5) adds a row. `404` rules as above.
```json
[{"id": "92e5a229-…", "transaction_id": "700e9dbd-…", "decision": "review", "score": "0.35002", "model_score": "0.00002",
  "reason_codes": ["VELOCITY_5M"], "rules_version": "1.0", "model_version": "v1", "thresholds_version": "1.0",
  "policy_version": "rules@1.0+model@v1+thresholds@1.0",
  "feature_snapshot": {"amount_minor": 300, "log_amount": 5.70711, "velocity_5m": 4, "velocity_1h": 4, "history_count_30d": 4,
                       "amount_zscore": 0.0, "is_new_merchant": 0, "category_share_30d": 1.0, "failed_24h": 0},
  "evidence_refs": ["92e5a229-…:VELOCITY_5M"], "created_at": "…"}]
```
`feature_snapshot` plus the three versions reproduce `decision`, `score` and `model_score` exactly (`backend/scripts/verify_decisions.py`). `evidence_refs` are the stable IDs the investigator (M4) may cite (plan A11).

### Rate limiting (M2, ADR-025)
Per API client, fixed one-second window, `LG_RATE_LIMIT_PER_SECOND` (default 1000). Applies to every `/v1` route. Fails open when Redis is unavailable.

### Analyst API (M5): `Authorization: Bearer <Supabase JWT>`
| Method & path | Who | What |
|---|---|---|
| `GET /v1/investigations?status=&priority=&current_decision=&created_from=&created_to=&cursor=&limit=` | analyst (own tenant), admin (all) | Case queue, priority then oldest first; `next_cursor` for the next page (keyset, constant cost). Each item has `payment` `{amount_minor, currency, merchant, mcc}` from the case's payment evidence (M9, so the queue needs no per-row call). Since M14 (ADR-052) also `score` (the engine's combined score), `current_decision` (the analyst's override if any, else the engine's), `due_at`, `customer_token` and `payment_at`; `current_decision=approve` lists the cases approved after review |
| `GET /v1/investigations/{id}` | same | Case with evidence, AI summary, actions history, current decision. Another tenant's case = 404. Since M11 a payment with a `device_id` adds a `device_link` evidence item, ID `<risk_decision_id>:DEVICE`: `device_id`, `customers_30d` (payer included), `payments_30d`, `failed_24h` and up to 10 `other_customers`, all from the same API client and counted over the device's **earlier** payments (the case payment excluded; at most the newest 500) |
| `GET /v1/investigations/{id}/related` | same | Related-entities graph (M11, ADR-047): the case's customer, their devices, and every customer seen on those devices, in the same API client over the 30 days up to the payment (two hops). `{case_id, transaction_id, customer_token, device_id, window: {days, until}, nodes: [{id: "customer:…"\|"device:…", type}], edges: [{source, target, payments, failed, last_seen}], truncated}`; edge counts include the case payment; at most 10 devices and 25 other customers per device (the payer's own edges are always kept), `truncated: true` when cut. A customer with no device in the window = the customer alone, no edges (a device-less payment from a customer who used devices earlier still shows those devices). Another tenant's case = 404 |
| `POST /v1/investigations/{id}/actions` `{action, note?, assignee?}` | same | `assign` / `note` / `escalate` / `approve` / `decline`; invalid in the current state = 409 `case-transition-invalid`; approve/decline add an override decision and a `transaction.decision_overridden` event. Since M14 (ADR-052): `assignee` other than the caller must be an analyst of the case's tenant (422 `unknown-assignee`); `escalate` clears the assignee; on an escalated case only an admin may `assign`, and only the assignee or an admin may approve or decline (403 `case-action-forbidden`). Case items and detail carry `tenant_id` |
| `GET /v1/overview?hours=24` (1–168) | same | Dashboard overview (M9): engine decision mix and hourly series, top reason codes, case backlog by status, analyst actions in the window. Admin: all tenants plus `llm` `{spend_usd, budget_usd}`. Since M14: `previous` `{since, until, decisions}`, the engine decisions of the equally long window before |
| `GET /v1/analysts` | same | M14 (ADR-052): `{items: [{user_id, role, tenant_id, email, last_seen_at}]}`, the analysts of the caller's tenant who have signed in (admin: every tenant's analysts; admins are never listed, so an admin can be the assignee only by assigning themselves); the assignee picker. `last_seen_at` is approximate (refreshed when an API process first sees the user's claims), and rows do not expire |
| `GET /v1/models?client_id=&runs=5` | same | M14 (ADR-052), the console's Models page: `{models: [{model_version, algo, role (active, shadow, inactive), trained_at, activated_at, training_metrics}], metrics_clients: [{client_id, name, last_computed_at}], client_id, runs}`. `training_metrics` are the artifact's held-out numbers from training. `runs` has the shape of `GET /v1/admin/model-metrics` items for `client_id` (default: the caller's client with the newest run). A client outside the caller's tenant, or one with no runs, is 404 |
| `GET /v1/demo` | analysts of `LG_DEMO_TENANT_ID`, admin (else 404) | ADR-055, the console's Demo traffic panel: `{simulator_online, running, running_until, rate_per_s, sent, decisions, labels_reported, scorecard, attacks: [{kind, at, payments, decisions}], pending_attacks, cooldown_s}`. `scorecard` holds `fraud_*` and `legit_*` counts (`sent`, `approve`, `review`, `decline`): the API's decisions against the simulator's ground truth, this session. 404 when no demo tenant is configured |
| `POST /v1/demo/start` `{minutes: 1–30}` · `POST /v1/demo/stop` | same | ADR-055: switch the demo merchant's live traffic on (ends by itself) or off; returns the status |
| `POST /v1/demo/attacks` `{kind: card_testing \| account_takeover \| device_ring}` | same | ADR-055: queue a scripted attack, 202 with the status. 409 `demo-cooldown` (with `Retry-After`) within 20 s of the previous attack; 503 `demo-offline` when the simulator is not running |
| `GET /v1/risk/config` | same | The rules, thresholds and model the engine serves now (read-only); 503 if no model is active. For a tree model (M16) `intercept` is null, `coefficients` is `{}` and `trees` gives the tree count |

### Webhooks (M5): `X-API-Key`
`POST /v1/webhook-endpoints {url, events}` → 201 with the signing `secret` **once**; `GET` lists (no secrets); `DELETE /{id}` disables. Events: `transaction.evaluated`, `transaction.decision_overridden`. Delivery body: `{"id", "type", "data"}`; headers `LedgerGuard-Signature: t=..,v1=..`, `LedgerGuard-Event-Id`, `-Event-Type`, `-Attempt`. Unsafe URLs = 422 `unsafe-webhook-url`. Retries: 10 s, 1 min, 5 min, 30 min, then dead (ADR-037).

**Delivery log (M15):** `GET /v1/webhook-endpoints/{id}/deliveries?status=&cursor=&limit=` (limit 1–100, default 50) → `{items, next_cursor}`, one item per attempt, newest first: `id, endpoint_id, event_id, event_type, attempt, status, http_status, last_error, next_retry_at, created_at`. No payload (match by `event_id`). `status` is one of pending/sending/succeeded/failed/dead (else 422); a bad cursor is 400. Works for a disabled endpoint too. Another merchant's endpoint is 404.

**Redelivery (M15):** `POST /v1/webhook-endpoints/{id}/deliveries/{delivery_id}/redeliver` → 202 `{id, endpoint_id, event_id, event_type, attempt, status: "pending"}`: one more attempt, due now, after the merchant fixed the endpoint. 404 if the delivery is not on the merchant's endpoint. 409 `delivery-not-redeliverable` (with `detail`) unless it is the latest attempt of a `dead` delivery on an active endpoint; a repeat or concurrent request finds the new attempt and gets 409, so an event is never scheduled twice. Audited as `webhook_delivery.redeliver` by `api_client:<id>`. If the new attempt fails it is dead again and can be redelivered again.

### Admin (M5): admin JWT
`POST/GET /v1/admin/api-clients`, `POST /v1/admin/api-clients/{id}/revoke`, `GET /v1/admin/models` (each item also has `shadow` and `activated_at` since M12), `POST /v1/admin/models/{version}/activate` (every API process switches within `LG_MODEL_REFRESH_S`, default 5 s, since M12; the response's `takes_effect` says which; a tree model may be activated since M16, ADR-054; before that it was `409 model-not-servable`), `POST /v1/admin/models/rollback` (M12: reactivates the most recently active other version; `404` if there is none). Activation and rollback audit the replaced version. Every change is audited; a refused request changes nothing and is not.

### `GET /v1/admin/model-metrics?client_id=<uuid>&runs=5` (M13, ADR-051): admin JWT
Weekly metrics from the newest `runs` (1–50, default 5) runs of `scripts/model_metrics.py` for one API client, newest run first: `{"items": [{"run_id", "cutoff", "computed_at", "maturity_days", "rules_version", "thresholds_version", "models": [{"model_version", "role" (active or shadow), "weeks": [{"week_start", "payments", "frauds", "flagged", "declined", "precision_flag", "recall_flag", "precision_decline", "recall_decline", "pr_auc", "degraded"}]}]}]}`. A metric is `null` when undefined (no fraud labelled, nothing flagged). Labels are those available at `cutoff`; payments younger than `maturity_days` are left out. Non-admin: 403.

### `POST /v1/outcomes` (M13, ADR-051): `X-API-Key`, `Idempotency-Key`
Body `{transaction_id, kind, occurred_at, reference}`, unknown fields rejected. `kind` is one of `chargeback`, `confirmed_fraud`, `confirmed_legit`, `refund`, `dispute_opened`. The label follows from the kind (`fraud`, `legit`, or none for a refund or an open dispute); the client cannot send one. `occurred_at` needs a time zone and must lie between the payment and now; within 5 minutes of either bound (clock skew) it is clamped to the bound, beyond that it is 422 `invalid-outcome`. Retries hash `occurred_at` in UTC, so the same instant in another offset replays. `reference` is the merchant's own ID (for example the chargeback ID), 1–128 printable characters, unique per merchant: a second report with the same reference under another key is 409 `outcome-reference-exists`. 201 → `{id, transaction_id, kind, label, reference, occurred_at, available_at}`; `available_at` is server time (when the platform learned it). Retries with the same key and body replay the response (`Idempotent-Replayed: true`); the key may be up to 247 characters; it is stored with a prefix ending in a space, which no client key may contain, so it never collides with a payment key. Another merchant's or an unknown transaction is 404 `transaction-not-found`. Audited as `outcome.recorded`. Analyst approve and decline on a case also append a label (`analyst_disposition`), in the same transaction as the override.

## Planned
| Method & path | Auth | Purpose | Milestone |
|---|---|---|---|
| Related entities by IP, email hash or card fingerprint (the identifiers are stored since M11; only devices are linked) | JWT | Further scenarios, each only with a measured need (ADR-047) | later |

Paths and field names in this table are proposals; each is fixed in its milestone's design. See [ROADMAP.md](ROADMAP.md).

**Known defect (M9.1):** `DELETE /v1/webhook-endpoints/{id}` disables the endpoint, but deliveries already scheduled for it are still attempted.

### Idempotency semantics (implemented M1, ADR-018)
- Keys are scoped per API client: two clients may use the same key independently.
- Canonical request hash = SHA-256 of the validated body as JSON with sorted keys, no whitespace, upper-cased currency. Field order and currency case therefore do not matter.
- The key is claimed, the transaction and audit event are written, and the response is stored in **one** Postgres transaction. A crash leaves nothing behind, so a retry is always safe.
- Concurrent duplicates: the claim is `INSERT … ON CONFLICT DO UPDATE … WHERE expired`. A duplicate waits on the primary key until the first request commits, then returns the stored response. No application locks are used.
- TTL 24 h (`LG_IDEMPOTENCY_TTL_S`). After expiry a reused key is treated as a new request. `python -m apps.worker janitor` purges expired keys; correctness does not depend on it.
- Replays return the same JSON document. Key order may differ, because the stored copy is `jsonb`.
