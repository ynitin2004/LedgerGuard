import { LATENCY } from "@/lib/landing-facts";

/**
 * The hero's decision stream: a fixed, looping script of synthetic payments. It is an
 * illustration, not live data, and the page says so. Every verdict follows the released
 * rule set and thresholds (backend/rules/v1.0.yaml, backend/policy/v1.0.yaml):
 *   combined = clamp(model + sum of soft weights, 0, 1)
 *   decline: any hard rule, or combined >= 0.80
 *   review:  any soft rule, or combined >= 0.30
 * Latencies stay inside the measured hot-path range (p50 12.5 ms to p99 49.9 ms).
 */

export type Verdict = "approve" | "review" | "decline";

export interface RuleHit {
  code: string;
  severity: "soft" | "hard";
  /** Soft rules only: the weight added to the model score. */
  weight?: number;
}

export interface StreamEvent {
  amount: string;
  merchant: string;
  customer: string;
  /** The model's score before rule weights. */
  model: number;
  rules: RuleHit[];
  ms: number;
}

const HOT_PATH = LATENCY.find((l) => l.id === "hot-path")!;
export const LATENCY_FLOOR = HOT_PATH.p50;
export const LATENCY_CEIL = HOT_PATH.p99;

export const REVIEW_AT = 0.3;
export const DECLINE_AT = 0.8;

const VELOCITY_5M: RuleHit = { code: "VELOCITY_5M", severity: "soft", weight: 0.35 };
const VELOCITY_1H: RuleHit = { code: "VELOCITY_1H", severity: "soft", weight: 0.2 };
const AMOUNT_ZSCORE: RuleHit = { code: "AMOUNT_ZSCORE", severity: "soft", weight: 0.2 };
const NEW_MERCHANT: RuleHit = { code: "NEW_MERCHANT", severity: "soft", weight: 0.1 };
const CATEGORY_SHIFT: RuleHit = { code: "CATEGORY_SHIFT", severity: "soft", weight: 0.1 };
const REPEAT_FAIL_24H: RuleHit = { code: "REPEAT_FAIL_24H", severity: "hard" };
const HIGH_AMOUNT_ABS: RuleHit = { code: "HIGH_AMOUNT_ABS", severity: "hard" };

export const EVENTS: StreamEvent[] = [
  { amount: "$42.18", merchant: "Northwind Grocers", customer: "cus_8f2a", model: 0.04, rules: [], ms: 13.2 },
  // The fifth $3.00 payment in five minutes: card testing.
  { amount: "$3.00", merchant: "Pixel Arcade", customer: "cus_51c9", model: 0.06, rules: [VELOCITY_5M], ms: 16.4 },
  // A business limit: 10,000.00 or more declines outright.
  {
    amount: "$12,000.00",
    merchant: "Harbor Electronics",
    customer: "cus_77d0",
    model: 0.22,
    rules: [HIGH_AMOUNT_ABS],
    ms: 14.1,
  },
  { amount: "$129.90", merchant: "Lumen Books", customer: "cus_0b3e", model: 0.03, rules: [], ms: 12.8 },
  {
    amount: "$1,840.00",
    merchant: "Atlas Travel",
    customer: "cus_e41f",
    model: 0.18,
    rules: [AMOUNT_ZSCORE, NEW_MERCHANT],
    ms: 21.4,
  },
  { amount: "$64.00", merchant: "Corner Pharmacy", customer: "cus_3a90", model: 0.05, rules: [], ms: 13.1 },
  { amount: "$289.00", merchant: "Vela Outdoor", customer: "cus_9d12", model: 0.09, rules: [CATEGORY_SHIFT], ms: 18.2 },
  { amount: "$25.00", merchant: "Quick Top-up", customer: "cus_c6e7", model: 0.12, rules: [REPEAT_FAIL_24H], ms: 26.5 },
  { amount: "$18.40", merchant: "Metro Transit", customer: "cus_2e61", model: 0.02, rules: [], ms: 12.6 },
  // 0.46 + 0.20 + 0.20 = 0.86, past the decline threshold.
  {
    amount: "$3,950.00",
    merchant: "Orbit Jewelers",
    customer: "cus_5b28",
    model: 0.46,
    rules: [AMOUNT_ZSCORE, VELOCITY_1H],
    ms: 24.7,
  },
  { amount: "$7.99", merchant: "Streamline Media", customer: "cus_a04d", model: 0.03, rules: [], ms: 13.4 },
  { amount: "$860.00", merchant: "Kiln Home", customer: "cus_f19b", model: 0.11, rules: [], ms: 47.9 },
  { amount: "$3.00", merchant: "Pixel Arcade", customer: "cus_51c9", model: 0.07, rules: [VELOCITY_5M], ms: 15.2 },
  { amount: "$54.20", merchant: "Northwind Grocers", customer: "cus_7c3d", model: 0.04, rules: [], ms: 19.6 },
];

export function combined(e: StreamEvent): number {
  const sum = e.rules.reduce((s, r) => s + (r.weight ?? 0), e.model);
  return Math.min(1, Math.max(0, Math.round(sum * 100) / 100));
}

export function verdictOf(e: StreamEvent): Verdict {
  const score = combined(e);
  if (e.rules.some((r) => r.severity === "hard") || score >= DECLINE_AT) return "decline";
  if (e.rules.length > 0 || score >= REVIEW_AT) return "review";
  return "approve";
}
