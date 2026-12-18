import { CaseActions, type AssigneeOption } from "@/app/cases/[id]/case-actions";
import { CopyId } from "@/components/copy-id";
import { DecisionBadge, PriorityMark, StatusPill } from "@/components/case-badges";
import { DueBadge } from "@/components/due-badge";
import type { Viewer } from "@/lib/case-state";
import { formatAmountCode, formatDateTime, mccLabel, paymentOf, shortId } from "@/lib/format";
import type { CaseDetail } from "@/lib/types";

/**
 * The case as one ledger line with its controls. First line: identity and state (short id,
 * engine decision with any override, case status, priority and due time, owner) and the
 * actions the viewer may take. Second line: the payment, the amount the largest figure on the
 * page, then merchant, customer, payment time and transaction.
 */
export function CaseHeader({
  detail,
  viewer,
  now,
  assignedLabel,
  assignees,
}: {
  detail: CaseDetail;
  viewer: Viewer;
  now: number;
  assignedLabel: string | null;
  assignees: AssigneeOption[];
}) {
  const payment = paymentOf(detail.evidence);
  const overriddenFrom = detail.current_decision !== detail.decision ? detail.decision : undefined;
  const merchant = typeof payment?.merchant === "string" ? payment.merchant : null;
  const mcc = typeof payment?.mcc === "string" ? payment.mcc : null;

  return (
    <header className="space-y-4 border-b pb-5">
      <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
        <div className="min-w-0 space-y-2.5">
          <div className="flex items-center gap-1">
            <h1 className="font-mono text-xl font-medium tracking-tight">
              <span className="sr-only">Case </span>
              <span title={detail.id}>{shortId(detail.id)}</span>
              <span className="sr-only">, full id {detail.id}</span>
            </h1>
            <CopyId value={detail.id} label="case" iconOnly />
          </div>
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-2">
            <DecisionBadge decision={detail.current_decision} overriddenFrom={overriddenFrom} size="md" />
            <StatusPill status={detail.status} size="md" />
            <span aria-hidden className="hidden h-4 w-px bg-border sm:block" />
            <PriorityMark priority={detail.priority} />
            <DueBadge dueAt={detail.due_at} status={detail.status} now={now} />
            <span className="text-sm text-muted-foreground">
              Owner{" "}
              <span className={assignedLabel ? "text-foreground" : undefined} title={detail.assigned_to ?? undefined}>
                {assignedLabel ?? "unassigned"}
              </span>
            </span>
          </div>
        </div>

        <div className="xl:max-w-[36rem] xl:shrink-0">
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

      <dl className="flex flex-wrap items-end gap-x-8 gap-y-3">
        <div>
          <dt className="sr-only">Amount</dt>
          <dd className="font-mono text-display leading-none font-medium tracking-tight tabular">
            {payment ? formatAmountCode(payment.amount_minor, payment.currency) : "Amount unavailable"}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-xs text-muted-foreground">Merchant</dt>
          <dd className="text-sm">
            <span translate="no" className="font-mono text-code">{merchant ?? "—"}</span>
            {mcc ? <span className="text-muted-foreground"> · {mccLabel(mcc)}</span> : null}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-xs text-muted-foreground">Customer</dt>
          <dd translate="no" className="max-w-56 truncate font-mono text-code" title={detail.customer_token ?? undefined}>
            {detail.customer_token ?? "—"}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-xs text-muted-foreground">Payment time</dt>
          <dd className="text-sm">
            {detail.payment_at ? <time dateTime={detail.payment_at}>{formatDateTime(detail.payment_at)}</time> : "—"}
          </dd>
        </div>
        <div className="min-w-0">
          <dt className="text-xs text-muted-foreground">Transaction</dt>
          <dd className="flex h-5 items-center">
            <CopyId value={detail.transaction_id} label="transaction" />
          </dd>
        </div>
      </dl>
    </header>
  );
}
