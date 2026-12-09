/**
 * Every number on the public landing page, copied from the repo's result documents. Nothing
 * here is estimated: each fact names the document and milestone it comes from, and the page
 * prints that source under the number. Update this file only from a new recorded run.
 */

export interface Source {
  doc: "docs/BENCHMARK.md" | "docs/MODEL_CARD.md" | "docs/LLM_COSTS.md";
  /** Where in the doc, in the doc's own words. */
  section: string;
}

export interface LatencyFact {
  id: string;
  label: string;
  /** What was measured, in one plain sentence. */
  context: string;
  unit: "ms";
  p50: number;
  p93: number;
  p97: number;
  p99: number;
  /** A target the run is judged against, if the plan sets one. */
  target?: { p99: number; label: string };
  note?: string;
  source: Source;
}

export interface Fact {
  id: string;
  /** The figure as printed (already formatted, exactly as in the source). */
  value: string;
  label: string;
  detail: string;
  source: Source;
}

/** Hot-path and retrieval latency. Always p50 / p93 / p97 / p99 (the project's standing rule). */
export const LATENCY: LatencyFact[] = [
  {
    id: "hot-path",
    label: "Decision hot path",
    context:
      "POST /v1/transactions at 200 requests/s for 60 s, 1.06 M transactions in the database, 10 % trace sampling. 12,002 requests, 0 errors.",
    unit: "ms",
    p50: 12.5,
    p93: 20.4,
    p97: 26.8,
    p99: 49.9,
    target: { p99: 100, label: "plan target: p99 < 100 ms at 200 RPS" },
    note: "Run 1 of 3 in M6 (target met in 3 of 3). In M9.1 the tail regressed until Postgres was sized for the data; after that, p99 60.9 to 89.5 ms, target met in 5 of 5.",
    source: { doc: "docs/BENCHMARK.md", section: "M6, hot path, 200 RPS, 10 % trace sampling" },
  },
  {
    id: "soak",
    label: "Ten-minute soak",
    context: "100 requests/s for 10 minutes: 60,002 requests, 0 errors, no drift.",
    unit: "ms",
    p50: 14.5,
    p93: 22.7,
    p97: 27.5,
    p99: 50.7,
    source: { doc: "docs/BENCHMARK.md", section: "M6, soak, 100 RPS for 10 min" },
  },
  {
    id: "retrieval",
    label: "Policy retrieval service",
    context:
      "Hybrid search with an int8 cross-encoder rerank, over HTTP, 600 requests on the second golden set. Analyst-side only, never on the payment path.",
    unit: "ms",
    p50: 147,
    p93: 176,
    p97: 183,
    p99: 195,
    source: { doc: "docs/BENCHMARK.md", section: "M8.1, service over HTTP (golden v2)" },
  },
];

/** Correctness, model and cost facts. */
export const FACTS: Fact[] = [
  {
    id: "replay",
    value: "0 of 1,037,781",
    label: "decisions changed on replay",
    detail:
      "verify_decisions.py replayed every stored engine decision from its feature snapshot and versions, and checked the 17 analyst overrides against the decisions they override. None came out different.",
    source: { doc: "docs/BENCHMARK.md", section: "M9.1 re-measure, decision replay" },
  },
  {
    id: "chaos",
    value: "892,881",
    label: "events reconciled after a chaos drill",
    detail:
      "Redis stopped, publisher and consumer killed, every DB connection cut, under 200 RPS. Outbox = topic = inbox; 37 duplicate deliveries absorbed by the inbox; 0 new dead letters.",
    source: { doc: "docs/BENCHMARK.md", section: "M6, chaos drill, 200 RPS for 180 s" },
  },
  {
    id: "recall",
    value: "64%",
    label: "of fraud caught by review + decline",
    detail:
      "Recall 0.641 at a 1.758 % false-positive rate on 9 held-out days of synthetic payments. Of the declines alone, 0.717 are fraud.",
    source: { doc: "docs/MODEL_CARD.md", section: "Full decision policy, held-out last 9 days" },
  },
  {
    id: "pr-auc",
    value: "0.5358",
    label: "model PR-AUC (ROC-AUC 0.9238)",
    detail:
      "Logistic regression on 8 features, exported as JSON and scored in pure Python. A gradient-boosting challenger reached 0.5344 and was not adopted.",
    source: { doc: "docs/MODEL_CARD.md", section: "Results, held-out last 9 days" },
  },
  {
    id: "llm",
    value: "$0.183083",
    label: "LLM spend to date, of a $2.00 cap",
    detail:
      "Every call reserves its worst-case cost in Postgres before it is sent, against a $2.00 all-time and $0.25 daily cap. Tests and CI use a mock model at $0.",
    source: { doc: "docs/LLM_COSTS.md", section: "Per phase, cumulative after M9" },
  },
];
