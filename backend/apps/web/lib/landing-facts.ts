/**
 * Every number on the public landing page, copied from the repo's result documents (latest
 * runs, M16 where M16 re-measured). Nothing here is estimated: each fact names the document
 * and section it comes from, and the page prints that source next to the number. Update this
 * file only from a new recorded run.
 */

export interface Source {
  doc: "docs/BENCHMARK.md" | "docs/MODEL_CARD.md" | "docs/LLM_COSTS.md" | "docs/DECISIONS.md" | "README.md";
  /** Where in the doc, in the doc's own words. */
  section: string;
}

export interface LatencyFact {
  id: string;
  label: string;
  /** What was measured, in one plain sentence. */
  context: string;
  p50: number;
  p93: number;
  p97: number;
  p99: number;
  /** The plan's target, when the run is judged against one. */
  target?: { p99: number; label: string };
  verdict?: string;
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

/** Latency, always p50 / p93 / p97 / p99 (the project's standing rule), in ms. */
export const LATENCY: LatencyFact[] = [
  {
    id: "hot-path",
    label: "Decision hot path at 200 req/s",
    context:
      "POST /v1/transactions for 60 s against a client seeded with 40,000 customers and 1,891,409 payments. 12,002 requests, 0 errors.",
    p50: 14.4,
    p93: 26.6,
    p97: 37.5,
    p99: 77.1,
    target: { p99: 100, label: "plan target p99 < 100 ms" },
    verdict: "Holds at 200 req/s.",
    source: { doc: "docs/BENCHMARK.md", section: "2026-12-14, M16 breaking point, step200" },
  },
  {
    id: "breaking",
    label: "The same path at 300 req/s",
    context:
      "The next step of the same run. The median barely moves; the tail waits on Postgres (idempotency insert, persist, commit). 75 iterations dropped.",
    p50: 19.7,
    p93: 278.3,
    p97: 455.9,
    p99: 676.2,
    target: { p99: 100, label: "plan target p99 < 100 ms" },
    verdict: "Breaks at 300 req/s, on this laptop.",
    source: { doc: "docs/BENCHMARK.md", section: "2026-12-14, M16 breaking point, step300" },
  },
  {
    id: "retrieval",
    label: "Policy retrieval service",
    context:
      "Hybrid search with an int8 cross-encoder rerank, over HTTP, 600 requests. Analyst side only, never on the payment path.",
    p50: 147,
    p93: 176,
    p97: 183,
    p99: 195,
    source: { doc: "docs/BENCHMARK.md", section: "2026-12-04, M8.1, service over HTTP (v2)" },
  },
];

/** Correctness, investigator and cost facts. */
export const FACTS: Fact[] = [
  {
    id: "replay",
    value: "1,890,036",
    label: "decisions replayed, 0 mismatches",
    detail:
      "verify-decisions replayed every stored decision from its feature snapshot and versions, including all 42,778 made by the shadow model in a promotion test, and checked 29 analyst overrides against the decisions they override.",
    source: { doc: "docs/BENCHMARK.md", section: "2026-12-14, M16 promotion gate 3, decision replay" },
  },
  {
    id: "chaos",
    value: "892,881",
    label: "events reconciled after a chaos drill",
    detail:
      "Redis stopped, publisher and consumer killed, every DB connection cut, a 2 s table lock, all under 200 req/s. Outbox = topic = inbox; 0 new dead letters.",
    source: { doc: "docs/BENCHMARK.md", section: "2026-12-04, M6, chaos drill" },
  },
  {
    id: "citations",
    value: "99.7%",
    label: "of AI citations point at held evidence",
    detail:
      "The real investigator wrote 297 case summaries on gpt-5.4-nano; judged faithfulness 0.90. A summary is advisory: it cannot change a decision.",
    source: { doc: "README.md", section: "What this project demonstrates, M16" },
  },
  {
    id: "llm",
    value: "$0.388189",
    label: "LLM spend to date, of a $2.00 cap",
    detail:
      "Every call reserves its worst-case cost in Postgres before it is sent, against $2.00 all-time and $0.25 a day. M16 measured $0.000499 per case.",
    source: { doc: "docs/LLM_COSTS.md", section: "Per phase, cumulative after M16" },
  },
];

/** The thresholds the engine serves (thresholds 1.1, from a constrained search). */
export const THRESHOLDS = {
  version: "1.1",
  review: 0.125,
  decline: 0.8,
  policy: "rules@1.1+model@v2+thresholds@1.1",
  source: { doc: "docs/MODEL_CARD.md", section: "M12 evaluation, threshold search → thresholds 1.1" } as Source,
};

/** Synthetic results next to the first real-data check, in the same unit (PR-AUC). */
export const REAL_DATA = {
  /** Test-set fraud rate: a model that knows nothing scores about this. */
  chance: 0.034,
  bars: [
    {
      id: "synthetic",
      label: "Platform features, synthetic fraud",
      value: 0.97,
      shown: "0.97",
      note: "the same features on the project's own generated fraud",
    },
    {
      id: "dataset",
      label: "Dataset's own 431 columns, IEEE-CIS",
      value: 0.5507,
      shown: "0.55",
      note: "reference: what the real data can support",
    },
    {
      id: "platform",
      label: "Platform's 13 features, IEEE-CIS",
      value: 0.0995,
      shown: "0.10",
      note: "LightGBM, 95% interval 0.094 to 0.105; about three times chance",
    },
  ],
  rows: "590,540 real card-not-present payments, 3.50% fraud, split by time",
  source: { doc: "docs/MODEL_CARD.md", section: "Real data: the IEEE-CIS fraud dataset (M16)" } as Source,
};
