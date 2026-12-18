import { Check, Clock3, X } from "lucide-react";

import { cn } from "@/lib/utils";
import { DECISION_LABEL, PRIORITY_LABEL, PRIORITY_MEANING, STATUS_LABEL } from "@/lib/format";
import type { CaseStatus, Decision, Priority } from "@/lib/types";

const DECISION_TONE: Record<Decision, string> = {
  decline: "bg-decline-soft text-decline ring-decline/30",
  review: "bg-review-soft text-review ring-review/30",
  approve: "bg-approve-soft text-approve ring-approve/30",
};

/** The verb on a decision pill: what the engine (or an override) did. */
export const DECISION_VERB: Record<Decision, string> = {
  decline: "Decline",
  review: "Review",
  approve: "Approve",
};

const DECISION_ICON = { decline: X, review: Clock3, approve: Check } as const;

/**
 * What the engine decided: a filled pill with an icon and the verb, so colour is never the
 * only cue. `overriddenFrom`: the engine's original decision when an analyst overrode it;
 * the pill then carries a small "overridden" marker and names the original in its title.
 */
export function DecisionBadge({
  decision,
  overriddenFrom,
  size = "sm",
  className,
}: {
  decision: Decision;
  overriddenFrom?: Decision;
  size?: "sm" | "md";
  className?: string;
}) {
  const Icon = DECISION_ICON[decision];
  const overridden = overriddenFrom !== undefined && overriddenFrom !== decision;
  return (
    <span
      className={cn("inline-flex flex-wrap items-center gap-x-1.5 gap-y-0.5", className)}
      title={overridden ? `Analyst override. The engine decided ${DECISION_VERB[overriddenFrom!]}.` : undefined}
    >
      <span
        className={cn(
          "inline-flex items-center gap-1 whitespace-nowrap rounded-md font-medium ring-1 ring-inset",
          size === "md" ? "h-7 px-2.5 text-sm" : "h-6 px-2 text-xs",
          DECISION_TONE[decision],
        )}
      >
        <Icon aria-hidden className={size === "md" ? "size-3.5" : "size-3"} strokeWidth={2.5} />
        {DECISION_VERB[decision]}
      </span>
      {overridden ? (
        <span className="text-2xs text-muted-foreground">
          overridden
          <span className="sr-only">, engine decided {DECISION_LABEL[overriddenFrom!].toLowerCase()}</span>
        </span>
      ) : null}
    </span>
  );
}

export const STATUS_DOT: Record<CaseStatus, string> = {
  open: "bg-primary",
  summarizing: "bg-advisory",
  summarized: "bg-advisory",
  needs_review: "bg-review",
  escalated: "bg-decline",
  closed: "bg-rule-strong",
};

/**
 * Workflow state of the case: an outlined pill with a state dot. Outlined (decision pills are
 * filled) so a status can't be read as a decision. Escalated is the one state that asks for
 * attention, so it alone gets a tinted frame.
 */
export function StatusPill({
  status,
  size = "sm",
  className,
}: {
  status: CaseStatus;
  size?: "sm" | "md";
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border font-medium whitespace-nowrap",
        size === "md" ? "h-7 px-2.5 text-sm" : "h-6 px-2 text-xs",
        status === "escalated"
          ? "border-decline/40 bg-decline-soft/60 text-decline"
          : status === "closed"
            ? "border-border text-muted-foreground"
            : "border-rule-strong text-foreground",
        className,
      )}
    >
      <span
        aria-hidden
        className={cn("size-1.5 rounded-full", STATUS_DOT[status], status === "summarizing" && "animate-pulse")}
      />
      {STATUS_LABEL[status]}
    </span>
  );
}

/** Kept for existing callers: the same pill. */
export const StatusBadge = StatusPill;

/**
 * Priority: P1 = the engine declined (4 h), P2 = sent to review (24 h). A short label, with
 * its meaning for screen readers and on hover.
 */
export function PriorityMark({ priority, withMeaning = false }: { priority: Priority; withMeaning?: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-sm font-semibold whitespace-nowrap tabular",
        priority === 1 ? "text-decline" : "text-review",
      )}
      title={PRIORITY_MEANING[priority]}
    >
      {PRIORITY_LABEL[priority]}
      {withMeaning ? (
        <span className="font-normal text-muted-foreground">{PRIORITY_MEANING[priority]}</span>
      ) : (
        <span className="sr-only">, {PRIORITY_MEANING[priority]}</span>
      )}
    </span>
  );
}
