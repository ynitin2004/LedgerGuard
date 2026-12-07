import type { ReactNode } from "react";
import { ArrowRight } from "lucide-react";

import { DecisionBadge, PriorityMark, StatusBadge } from "@/components/case-badges";
import { formatDateTime, formatMoney, paymentOf, shortId } from "@/lib/format";
import type { CaseDetail } from "@/lib/types";

function Meta({ label, children, wide = false }: { label: string; children: ReactNode; wide?: boolean }) {
  return (
    <div className={wide ? "col-span-2 min-w-0 sm:col-span-1" : "min-w-0"}>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="mt-0.5 text-sm break-all">{children}</dd>
    </div>
  );
}

/**
 * The authoritative facts of the case: amount, what the engine decided, what the decision
 * is now (an analyst override appends a decision; it never edits the original), workflow
 * status and ownership.
 */
export function CaseHeader({ detail, me }: { detail: CaseDetail; me: string }) {
  const payment = paymentOf(detail.evidence);
  const overridden = detail.current_decision !== detail.decision;
  const merchant = typeof payment?.merchant === "string" ? payment.merchant : null;
  const mcc = typeof payment?.mcc === "string" ? payment.mcc : null;

  return (
    <header className="space-y-5 border-b pb-6">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <PriorityMark priority={detail.priority} withMeaning />
        <StatusBadge status={detail.status} />
      </div>

      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div className="min-w-0 space-y-1">
          <h1 className="text-[1.75rem] leading-9 font-semibold tracking-tight tabular">
            {payment ? formatMoney(payment.amount_minor, payment.currency) : "Amount unavailable"}
            <span className="sr-only">, case {detail.id}</span>
          </h1>
          {merchant ? (
            <p className="text-sm text-muted-foreground">
              Merchant <span translate="no" className="font-mono text-foreground">{merchant}</span>
              {mcc ? (
                <>
                  , category <span translate="no" className="font-mono text-foreground">{mcc}</span>
                </>
              ) : null}
            </p>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-sm" aria-label="Decision">
          <span className="text-muted-foreground">Engine</span>
          <DecisionBadge decision={detail.decision} className="h-6 px-2 text-sm" />
          {overridden ? (
            <>
              <ArrowRight aria-hidden className="size-4 text-muted-foreground" />
              <span className="text-muted-foreground">Now</span>
              <DecisionBadge decision={detail.current_decision} className="h-6 px-2 text-sm" />
              <span className="text-xs text-muted-foreground">analyst override</span>
            </>
          ) : null}
        </div>
      </div>

      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        <Meta label="Transaction" wide>
          <span translate="no" className="font-mono text-[0.8125rem]" title={detail.transaction_id}>
            {detail.transaction_id}
          </span>
        </Meta>
        <Meta label="Case" wide>
          <span translate="no" className="font-mono text-[0.8125rem]" title={detail.id}>
            {detail.id}
          </span>
        </Meta>
        <Meta label="Opened">
          <time dateTime={detail.created_at}>{formatDateTime(detail.created_at)}</time>
        </Meta>
        <Meta label="Assignee">
          {detail.assigned_to === null ? (
            <span className="text-muted-foreground">Unassigned</span>
          ) : detail.assigned_to === me ? (
            "You"
          ) : (
            <span translate="no" className="font-mono text-[0.8125rem]" title={detail.assigned_to}>
              {shortId(detail.assigned_to)}
            </span>
          )}
        </Meta>
      </dl>
    </header>
  );
}
