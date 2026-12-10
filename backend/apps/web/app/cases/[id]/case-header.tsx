import type { ReactNode } from "react";
import { ArrowRight } from "lucide-react";

import { CaseActions, type AssigneeOption } from "@/app/cases/[id]/case-actions";
import { CopyId } from "@/components/copy-id";
import { DecisionBadge, PriorityMark, StatusPill } from "@/components/case-badges";
import { DueBadge } from "@/components/due-badge";
import { ScoreMeter } from "@/components/score-meter";
import type { Viewer } from "@/lib/case-state";
import { formatDateTime, formatMoney, paymentOf } from "@/lib/format";
import type { Thresholds } from "@/lib/score";
import type { CaseDetail } from "@/lib/types";

function Meta({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 items-center justify-between gap-4 px-4 py-2 sm:block sm:px-5 sm:py-3">
      <dt className="text-sm text-muted-foreground sm:text-xs">{label}</dt>
      <dd className="flex min-h-6 min-w-0 items-center text-sm sm:mt-0.5">{children}</dd>
    </div>
  );
}

/**
 * The case, read like a ledger entry with its controls: state (priority, status pill, due
 * time) and the actions on the first line, then the amount and what was decided (an analyst
 * override appends a decision; it never edits the original), then the reference data.
 */
export function CaseHeader({
  detail,
  viewer,
  thresholds,
  now,
  assignedLabel,
  assignees,
}: {
  detail: CaseDetail;
  viewer: Viewer;
  thresholds: Thresholds | null;
  now: number;
  assignedLabel: string | null;
  assignees: AssigneeOption[];
}) {
  const payment = paymentOf(detail.evidence);
  const overridden = detail.current_decision !== detail.decision;
  const merchant = typeof payment?.merchant === "string" ? payment.merchant : null;
  const mcc = typeof payment?.mcc === "string" ? payment.mcc : null;

  return (
    <header className="rounded-lg border bg-surface">
      <div className="flex flex-col gap-5 px-4 pt-4 pb-5 sm:px-5 xl:flex-row xl:items-start xl:justify-between">
        <div className="min-w-0 space-y-4">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
            <PriorityMark priority={detail.priority} withMeaning />
            <StatusPill status={detail.status} />
            <DueBadge dueAt={detail.due_at} status={detail.status} now={now} />
          </div>

          <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:gap-8">
            <div className="min-w-0">
              <h1 className="text-display font-semibold tracking-tight tabular">
                {payment ? formatMoney(payment.amount_minor, payment.currency) : "Amount unavailable"}
                <span className="sr-only">, case {detail.id}</span>
              </h1>
              {merchant ? (
                <p className="mt-0.5 text-sm text-muted-foreground">
                  <span translate="no" className="font-mono text-code text-foreground">{merchant}</span>
                  {mcc ? (
                    <>
                      {", category "}
                      <span translate="no" className="font-mono text-code text-foreground">{mcc}</span>
                    </>
                  ) : null}
                </p>
              ) : null}
            </div>

            <div className="min-w-0 sm:border-l sm:pl-6" role="group" aria-label="Decision">
              <p className="text-xs text-muted-foreground">Decision</p>
              <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
                <span className="text-muted-foreground">Engine</span>
                <DecisionBadge decision={detail.decision} size="md" />
                {overridden ? (
                  <>
                    <ArrowRight aria-hidden className="size-4 text-muted-foreground" />
                    <span className="text-muted-foreground">Analyst</span>
                    <DecisionBadge decision={detail.current_decision} size="md" />
                    <span className="sr-only">(analyst override)</span>
                  </>
                ) : null}
              </div>
            </div>

            <div className="min-w-0 sm:border-l sm:pl-6" role="group" aria-label="Score">
              <p className="text-xs text-muted-foreground">Score</p>
              <div className="mt-1 flex h-6 items-center">
                <ScoreMeter score={detail.score} thresholds={thresholds} />
              </div>
            </div>
          </div>
        </div>

        <div className="xl:max-w-[34rem] xl:shrink-0">
          <CaseActions
            caseId={detail.id}
            status={detail.status}
            assignedTo={detail.assigned_to}
            assignedLabel={assignedLabel}
            viewer={viewer}
            currentDecision={detail.current_decision}
            assignees={assignees}
          />
        </div>
      </div>

      <dl className="grid border-t max-sm:divide-y sm:grid-cols-2 md:grid-cols-4 md:divide-x sm:[&>div:nth-child(n+3)]:max-md:border-t">
        <Meta label="Transaction">
          <CopyId value={detail.transaction_id} label="transaction" />
        </Meta>
        <Meta label="Case">
          <CopyId value={detail.id} label="case" />
        </Meta>
        <Meta label="Customer">
          <span translate="no" className="truncate font-mono text-code" title={detail.customer_token ?? undefined}>
            {detail.customer_token ?? "—"}
          </span>
        </Meta>
        <Meta label="Payment time">
          {detail.payment_at ? <time dateTime={detail.payment_at}>{formatDateTime(detail.payment_at)}</time> : "—"}
        </Meta>
      </dl>
    </header>
  );
}
