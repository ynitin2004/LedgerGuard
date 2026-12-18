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
  /** Tenant that owns the case (admins see every tenant's cases). */
  tenant_id: string;
  /** What the engine decided. */
  decision: Decision;
  /** The analyst's override if any, else the engine's decision (M14). */
  current_decision: Decision;
  /** The engine's combined score (0-1) from the case's scores evidence; null if missing. */
  score: number | null;
  priority: Priority;
  status: CaseStatus;
  assigned_to: string | null;
  /** Stored when the case opens: +4 h for declines, +24 h for reviews (ADR-052). */
  due_at: string | null;
  customer_token: string | null;
  payment_at: string | null;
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

/** GET /v1/overview?hours=1..168 (M9 dashboard). Counts are integers; LLM money is decimal strings. */
export type DecisionCounts = Record<Decision, number>;

export interface HourlyDecisions extends DecisionCounts {
  /** Start of the hour, ISO 8601 (UTC). Hours with no payments are omitted. */
  hour: string;
}

export interface Overview {
  window_hours: number;
  since: string;
  scope: "tenant" | "all_tenants";
  decisions: DecisionCounts;
  hourly: HourlyDecisions[];
  /** Reason codes on review/decline decisions in the window, most frequent first (max 8). */
  top_reasons: { code: string; count: number }[];
  /** Every case of the tenant by status (not limited to the window). */
  cases_by_status: Partial<Record<CaseStatus, number>>;
  /** Analyst actions in the window. */
  analyst_actions: Partial<Record<CaseAction, number>>;
  /** Admin only. */
  llm?: { spend_usd: string; budget_usd: string };
  /** M14: engine decisions of the equally long window before `since`. Cases have no previous figure. */
  previous?: { since: string; until: string; decisions: DecisionCounts };
}

/** GET /v1/analysts (M14): analysts who have signed in. Admin callers get every tenant's. */
export interface AnalystEntry {
  user_id: string;
  role: "analyst";
  tenant_id: string;
  email: string | null;
  last_seen_at: string | null;
}

/** GET /v1/investigations/{id}/related (M11): customer -> devices -> customers, 30 days. */
export interface RelatedNode {
  id: string; // "customer:<token>" | "device:<id>"
  type: "customer" | "device" | string;
}

export interface RelatedEdge {
  source: string;
  target: string;
  payments: number;
  failed: number;
  last_seen: string | null;
}

export interface RelatedGraph {
  case_id: string;
  transaction_id: string;
  customer_token: string | null;
  device_id: string | null;
  window: { days: number; until: string };
  nodes: RelatedNode[];
  edges: RelatedEdge[];
  truncated: boolean;
}

/** GET /v1/models (M14). Metrics are read defensively: artifacts differ by algorithm. */
export type ModelRole = "active" | "shadow" | "inactive";

export interface RegisteredModel {
  model_version: string;
  algo: string;
  role: ModelRole;
  trained_at: string | null;
  activated_at: string | null;
  training_metrics: Record<string, unknown>;
}

export interface MetricWeek {
  week_start: string;
  payments: number;
  frauds: number;
  flagged: number;
  declined: number;
  precision_flag: number | null;
  recall_flag: number | null;
  precision_decline: number | null;
  recall_decline: number | null;
  pr_auc: number | null;
  degraded: boolean;
}

export interface MetricRun {
  run_id: string;
  cutoff: string;
  computed_at: string | null;
  maturity_days: number;
  rules_version: string;
  thresholds_version: string;
  models: { model_version: string; role: "active" | "shadow"; weeks: MetricWeek[] }[];
}

export interface ModelsOverview {
  models: RegisteredModel[];
  metrics_clients: { client_id: string; name: string; last_computed_at: string | null }[];
  client_id: string | null;
  runs: MetricRun[];
}

/** GET /v1/risk/config: the rules, thresholds and model the engine serves now. */
export interface RuleCondition {
  feature: string;
  op: string;
  value: number;
}

export interface RiskRule {
  code: string;
  description: string;
  severity: "hard" | "soft";
  weight: number;
  when: RuleCondition[];
}

export interface RiskConfig {
  policy_version: string;
  rules: { version: string; rules: RiskRule[] };
  thresholds: { version: string; review_threshold: number; decline_threshold: number };
  model: {
    version: string;
    algo: string;
    intercept: number;
    coefficients: Record<string, number>;
    /** Training-time metrics as stored in the model artifact; read defensively. */
    metrics: Record<string, unknown>;
    training: Record<string, unknown>;
  };
}

/** GET /v1/demo (ADR-055): the demo merchant's switch and this simulator session's counts. */
export const DEMO_ATTACK_KINDS = ["card_testing", "account_takeover", "device_ring"] as const;
export type DemoAttackKind = (typeof DEMO_ATTACK_KINDS)[number];

export interface DemoScorecard {
  fraud_sent?: number;
  fraud_approve?: number;
  fraud_review?: number;
  fraud_decline?: number;
  legit_sent?: number;
  legit_approve?: number;
  legit_review?: number;
  legit_decline?: number;
}

export interface DemoAttack {
  kind: DemoAttackKind;
  at: string;
  payments: number;
  decisions: Partial<DecisionCounts>;
}

export interface DemoStatus {
  simulator_online: boolean;
  running: boolean;
  running_until: string | null;
  rate_per_s: number;
  sent: number;
  decisions: Partial<DecisionCounts>;
  labels_reported: number;
  scorecard: DemoScorecard;
  /** Newest first, at most 5. */
  attacks: DemoAttack[];
  pending_attacks: number;
  /** Seconds until the next attack may be sent (0 = now). */
  cooldown_s: number;
}
