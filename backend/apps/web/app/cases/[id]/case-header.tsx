import type { ReactNode } from "react";
import { ArrowRight } from "lucide-react";

import { CopyId } from "@/components/copy-id";
import { DecisionBadge, PriorityMark, StatusBadge } from "@/components/case-badges";
import { formatDateTime, formatMoney, paymentOf } from "@/lib/format";
import type { CaseDetail } from "@/lib/types";

function Meta({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 items-center justify-between gap-4 px-4 py-2 sm:block sm:px-5 sm:py-3">
      <dt className="text-sm text-muted-foreground sm:text-xs">{label}</dt>
      <dd className="flex min-h-6 items-center text-sm sm:mt-0.5">{children}</dd>
    </div>
  );
}

/**
 * The authoritative facts of the case, read like a ledger entry: the amount, then what was
 * decided (an analyst override appends a decision; it never edits the original), then the
 * reference data. The decision sits next to the amount it applies to. Ownership lives in
 * the action panel, next to the control that changes it.
 */
export function CaseHeader({ detail }: { detail: CaseDetail }) {
  const payment = paymentOf(detail.evidence);
  const overridden = detail.current_decision !== detail.decision;
  const merchant = typeof payment?.merchant === "string" ? payment.merchant : null;
  const mcc = typeof payment?.mcc === "string" ? payment.mcc : null;

  return (
    <header className="rounded-lg border bg-surface">
      <div className="space-y-4 px-4 pt-4 pb-5 sm:px-5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <PriorityMark priority={detail.priority} withMeaning />
          <StatusBadge status={detail.status} />
        </div>

        <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:gap-10">
          <div className="min-w-0">
            <h1 className="text-display font-semibold tracking-tight tabular">
              {payment ? formatMoney(payment.amount_minor, payment.currency) : "Amount unavailable"}
              <span className="sr-only">, case {detail.id}</span>
            </h1>
            {merchant ? (
              <p className="mt-0.5 text-sm text-muted-foreground">
                <span translate="no" className="font-mono text-[0.8125rem] text-foreground">{merchant}</span>
                {mcc ? (
                  <>
                    {", category "}
                    <span translate="no" className="font-mono text-[0.8125rem] text-foreground">{mcc}</span>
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
        </div>
      </div>

      <dl className="grid border-t max-sm:divide-y sm:grid-cols-2 md:grid-cols-4 md:divide-x sm:[&>div:nth-child(n+3)]:max-md:border-t">
        <Meta label="Transaction">
          <CopyId value={detail.transaction_id} label="transaction" />
        </Meta>
        <Meta label="Case">
          <CopyId value={detail.id} label="case" />
        </Meta>
        <Meta label="Opened">
          <time dateTime={detail.created_at}>{formatDateTime(detail.created_at)}</time>
        </Meta>
        <Meta label="Last activity">
          <time dateTime={detail.updated_at}>{formatDateTime(detail.updated_at)}</time>
        </Meta>
      </dl>
    </header>
  );
}
