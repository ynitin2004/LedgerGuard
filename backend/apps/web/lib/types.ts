/** Shapes returned by the LedgerGuard analyst API (docs/API_SPEC.md, M5). */

export const CASE_STATUSES = [
  "open",
  "summarizing",
  "summarized",
  "needs_review",
  "escalated",
  "closed",
] as const;
export type CaseStatus = (typeof CASE_STATUSES)[number];

export const CASE_ACTIONS = ["assign", "note", "escalate", "approve", "decline"] as const;
export type CaseAction = (typeof CASE_ACTIONS)[number];

export type Decision = "approve" | "review" | "decline";

/** 1 = the engine declined, 2 = sent to review. Lower is more urgent. */
export type Priority = 1 | 2;

export interface RiskFactor {
  claim: string;
  evidence_ids: string[];
}

export interface CaseSummary {
  summary: string;
  confidence: "low" | "medium" | "high";
  risk_factors: RiskFactor[];
  recommended_action: string;
}

/**
 * Evidence items, keyed by a stable id that the AI summary cites:
 * `<decision>:SCORES`, `<decision>:FEATURES`, `<decision>:<RULE>`, `txn:<uuid>`,
 * `merchant:<id>:<hash>`, `kb:<chunk_id>` (handbook excerpt). Values are numbers or
 * strings copied from the database.
 */
export interface EvidenceItem {
  id: string;
  kind:
    | "payment"
    | "scores"
    | "features"
    | "rule_hit"
    | "prior_payment"
    | "merchant_stats"
    | "policy"
    | string;
  [field: string]: unknown;
}

export interface CaseListItem {
  id: string;
  transaction_id: string;
  decision: Decision;
  priority: Priority;
  status: CaseStatus;
  assigned_to: string | null;
  summary: CaseSummary | null;
  /** From the case's payment evidence; null only if the case has none. */
  payment: PaymentBrief | null;
  created_at: string;
  updated_at: string;
}

export interface PaymentBrief {
  amount_minor: number;
  currency: string;
  merchant: string | null;
  mcc: string | null;
}

export interface CaseActionRecord {
  action: CaseAction;
  actor_id: string;
  actor_role: string;
  note: string | null;
  from_status: CaseStatus;
  to_status: CaseStatus;
  created_at: string | null;
}

export interface CaseDetail extends CaseListItem {
  evidence: EvidenceItem[];
  evidence_refs: string[];
  llm_model: string | null;
  prompt_version: string | null;
  attempts: number;
  last_error: string | null;
  actions: CaseActionRecord[];
  current_decision: Decision;
}

export interface CasePage {
  items: CaseListItem[];
  next_cursor: string | null;
}

/** RFC 9457 problem+json, as produced by backend/apps/api/problems.py. */
export interface Problem {
  type?: string;
  title?: string;
  status: number;
  detail?: string;
}
