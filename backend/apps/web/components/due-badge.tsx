import { AlarmClock, Clock } from "lucide-react";

import { dueState, formatSpan, formatSpanCompact } from "@/lib/case-state";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CaseStatus } from "@/lib/types";

/**
 * Time left to the case's stored due time (4 h for declines, 24 h for reviews, ADR-052).
 * Overdue cases read in the decline ink with an alarm icon and the word, so colour is never
 * the only cue; closed cases no longer have a due time that matters.
 * `compact`: "In 39m" / "18m overdue" for queue rows; otherwise "Due in 3 h 12 min".
 */
export function DueBadge({
  dueAt,
  status,
  now,
  compact = false,
  className,
}: {
  dueAt: string | null;
  status: CaseStatus;
  now: number;
  compact?: boolean;
  className?: string;
}) {
  const state = dueState(dueAt, status, now);
  const title = dueAt ? `Due ${formatDateTime(dueAt)}` : undefined;

  if (state.kind === "done") {
    return compact ? <span className={cn("text-muted-foreground", className)}>—</span> : null;
  }
  if (state.kind === "none") {
    return <span className={cn("text-sm text-muted-foreground", className)}>No due time</span>;
  }

  const span = compact ? formatSpanCompact(state.ms) : formatSpan(state.ms);
  const overdue = state.kind === "overdue";
  const Icon = overdue ? AlarmClock : Clock;
  const text = compact ? (overdue ? `${span} overdue` : `In ${span}`) : overdue ? `Overdue ${span}` : `Due in ${span}`;

  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap tabular",
        compact ? "text-code font-medium" : "h-7 rounded-full border px-2.5 text-xs font-medium",
        overdue
          ? cn("text-decline", !compact && "border-decline/40 bg-decline-soft")
          : state.kind === "soon"
            ? cn("text-review", !compact && "border-review/40 bg-review-soft")
            : cn(compact ? "text-muted-foreground" : "border-rule-strong text-foreground"),
        className,
      )}
    >
      {compact ? null : <Icon aria-hidden className="size-3.5 shrink-0" />}
      {text}
    </span>
  );
}
