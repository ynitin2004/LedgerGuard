import { cn } from "@/lib/utils";
import {
  DECISION_LABEL,
  PRIORITY_LABEL,
  PRIORITY_MEANING,
  STATUS_LABEL,
} from "@/lib/format";
import type { CaseStatus, Decision, Priority } from "@/lib/types";

const DECISION_TONE: Record<Decision, string> = {
  decline: "bg-decline-soft text-decline ring-decline/25",
  review: "bg-review-soft text-review ring-review/25",
  approve: "bg-approve-soft text-approve ring-approve/25",
};

/** What the engine (or an override) decided. Colour is backed by the word, never alone. */
export function DecisionBadge({
  decision,
  size = "sm",
  className,
}: {
  decision: Decision;
  size?: "sm" | "md";
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-sm font-medium whitespace-nowrap ring-1 ring-inset",
        size === "md" ? "h-6 px-2 text-code" : "h-5 px-1.5 text-xs",
        DECISION_TONE[decision],
        className,
      )}
    >
      {DECISION_LABEL[decision]}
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

/** Workflow state of the case: neutral text with a small state dot. */
export function StatusBadge({ status, className }: { status: CaseStatus; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-sm whitespace-nowrap",
        status === "closed" ? "text-muted-foreground" : "text-foreground",
        className,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", STATUS_DOT[status])} />
      {STATUS_LABEL[status]}
    </span>
  );
}

/**
 * Priority: P1 = the engine declined, P2 = sent to review. Rendered as a short label with
 * its meaning available to screen readers and on hover.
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
      <span
        aria-hidden
        className={cn("h-3.5 w-1 rounded-full", priority === 1 ? "bg-decline" : "bg-review")}
      />
      {PRIORITY_LABEL[priority]}
      {withMeaning ? (
        <span className="font-normal text-muted-foreground">{PRIORITY_MEANING[priority]}</span>
      ) : (
        <span className="sr-only">, {PRIORITY_MEANING[priority]}</span>
      )}
    </span>
  );
}

/** The case header's status: the same dot and word, framed as a pill so it reads as state. */
export function StatusPill({ status, className }: { status: CaseStatus; className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex h-7 items-center gap-1.5 rounded-full border px-2.5 text-xs font-medium whitespace-nowrap",
        status === "escalated"
          ? "border-decline/40 bg-decline-soft text-decline"
          : status === "closed"
            ? "border-border bg-muted text-muted-foreground"
            : "border-rule-strong text-foreground",
        className,
      )}
    >
      <span aria-hidden className={cn("size-1.5 rounded-full", STATUS_DOT[status])} />
      {STATUS_LABEL[status]}
    </span>
  );
}
