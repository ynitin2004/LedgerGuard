# LLM cost ledger

**Budget: $2.00 for the entire project** (user decision, 2026-12-03), enforced in code (ADR-035): every call reserves its worst-case cost in Postgres (`llm_usage`) before it is sent, under a lock, against the $2.00 all-time cap and a $0.25 per-day cap. Tests and CI use the mock LLM and cost $0.

Numbers below come from the `llm_usage` table (`python -m apps.worker llm-spend`), priced at each model's published rates: gpt-5.4-nano $0.20 / $1.25 and, for the M8.1 and M16 judges only, gpt-5.4-mini $0.75 / $4.50 per 1M input / output tokens ([OpenAI model page](https://developers.openai.com/docs/models/gpt-5.4-nano)). The OpenAI billing dashboard is the final word; this ledger is designed to over-estimate rather than under-estimate.

## Per phase
| Phase | LLM cost | Cumulative | Remaining |
|---|---|---|---|
| M0–M3 | $0.000000 | $0.000000 | $2.000000 |
| Pre-M4 key + model check | $0.000153 | $0.000153 | $1.999847 |
| M4 (AI investigator) | $0.005012 | $0.005165 | $1.994835 |
| M5 (analyst API, webhooks) | $0.000000 | $0.005165 | $1.994835 |
| M6 (failure matrix, observability, scaling) | $0.000000 | $0.005165 | $1.994835 |
| M7 (corpus, tsvector baseline, golden set) | $0.000000 | $0.005165 | $1.994835 |
| M8 (retrieval, faithfulness eval) | $0.038507 | $0.043673 | $1.956327 |
| M8.1 (faithfulness tuning + final v2 run) | $0.139410 | $0.183083 | $1.816917 |
| M9 (analyst dashboard; mock LLM) | $0.000000 | $0.183083 | $1.816917 |
| M9.1, M11 (mock LLM) | $0.000000 | $0.183083 | $1.816917 |
| **M12 (evaluation, shadow scoring, benchmarks; 256,459 mock summaries)** | **$0.000000** | **$0.183083** | **$1.816917** |
| **M13 (outcomes, labels, dataset builder, model metrics; no LLM calls)** | **$0.000000** | **$0.183083** | **$1.816917** |
| **M15 (contract tests, delivery log, failure drills, benchmarks; investigator on the mock provider)** | **$0.000000** | **$0.183083** | **$1.816917** |
| **M14 (console v2: queue fields, analyst directory, Models page; no LLM calls, investigator on the mock provider)** | **$0.000000** | **$0.183083** | **$1.816917** |
| **M16 so far: real investigator batch attempted, the key was expired (HTTP 401 on every call, nothing billed); one reservation left open when the run was stopped** | **$0.000794 (reserved, not billed)** | **$0.183877** | **$1.816123** |
| **M16: real investigator batch, new key: 297 summaries on `gpt-5.4-nano` ($0.148281) and 49 judged on `gpt-5.4-mini` ($0.056031)** | **$0.204312** | **$0.388189** | **$1.611811** |
| Demo merchant and video (ADR-055): `gpt-5.4-nano` summaries for live demo cases during setup, nine recording takes and the final take | $0.045810 | $0.433999 | $1.566001 |

The milestones planned after M9 ([ROADMAP.md](ROADMAP.md)) expect $0 of LLM spend. Any paid run is announced with an estimate first, as before.

## M4 calls (2026-12-03)
| What | Model | Calls | Tokens in / out | Cost | How it was recorded |
|---|---|---|---|---|---|
| Model choice: gpt-5.4-nano vs gpt-4o-mini | both | 2 | 248 / 115 | $0.000153 | exact (from returned usage) |
| Demo run 1, prompt `inv-v1` | gpt-5.4-nano | 4 | ≤ 2,940 / ≤ 1,600 | ≤ $0.002588 | **upper bound**: these calls hit the output cap before the billing fix recorded tokens on errors; back-filled at 735 in / 400 out each |
| Diagnostic call | gpt-5.4-nano | 1 | 735 / 304 | $0.000527 | exact |
| Demo run 2, prompt `inv-v2` (2 cases) | gpt-5.4-nano | 2 | 1,683 / 409 | $0.000848 | exact |
| Demo run 3, prompt `inv-v3` (2 cases) | gpt-5.4-nano | 2 | 1,709 / 566 | $0.001049 | exact |
| **Total** | | 11 + 1 back-fill row | | **$0.005165** | |

## M8 calls (2026-12-04)
User-approved cap: $0.15 for the phase, enforced by the ledger. `eval_faithfulness.py` reserves against `min($2.00, spend so far + $0.15)`.

| What | Model | Calls | Tokens in / out | Cost | How it was recorded |
|---|---|---|---|---|---|
| Faithfulness answers, `rag-answer-v1` (30 held-out questions × 2 configurations) | gpt-5.4-nano | 60 | 53,388 / 9,578 | $0.022650 | exact |
| Faithfulness judge, `rag-judge-v1` | gpt-5.4-nano | 59 | 45,080 / 5,473 | $0.015857 | exact |
| **Total** | | 119 | 98,468 / 15,051 | **$0.038507** | |

Embeddings and reranking are local (fastembed, ADR-042) and cost $0. CI uses the mock LLM.

## M8.1 calls (2026-12-04)
The user approved $0.30 for the phase (ADR-044). Each run had its own cap, enforced by the ledger: $0.15 for tuning and $0.10 for the final run. Before the first call I checked the judge's price on OpenAI's gpt-5.4-mini model page: $0.75 / $4.50 per 1M tokens.

| What | Model | Calls | Tokens in / out | Cost | How it was recorded |
|---|---|---|---|---|---|
| Tuning on v1 dev: answers from chunks, prompt `rag-answer-v1` | gpt-5.4-nano | 30 | 24,883 / 4,646 | $0.010784 | exact |
| Answers from parent documents, prompt `rag-answer-v2` (30 tuning + 60 final) | gpt-5.4-nano | 90 | 79,454 / 11,200 | $0.029891 | exact |
| Judge, `rag-judge-v1` (60 tuning + 60 final) | gpt-5.4-mini | 120 | 63,937 / 11,285 | $0.098735 | exact |
| **Total** | | 240 | 168,274 / 27,131 | **$0.139410** | |

Spend on 2026-12-04 (M8 + M8.1) was $0.177918, under the $0.25 daily cap.

**Unit cost (inv-v3):** about 750–925 input and 210–350 output tokens per case → **≈ $0.0004–0.0006 per case**, so the remaining budget covered roughly 3,000–4,500 investigations then. M16 measured $0.000499 per case on inv-v4, so the $1.61 left after M16 covers about 3,200.

## How spend is kept low
- Mock LLM by default (`LG_LLM_PROVIDER=mock`); the real provider is opt-in.
- Compact evidence JSON (no whitespace, rounded features, only the fields that matter).
- Strict JSON-schema output (no reformatting retries), at most 2 attempts per case, 500 output tokens max, low reasoning effort.
- Brevity rules in the prompt (2-sentence summary, ≤ 3 factors, short claims): output tokens cost 6× input tokens.
- Only review/decline payments are investigated; approved ones never reach the LLM.
