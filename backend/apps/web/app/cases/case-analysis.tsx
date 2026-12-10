import type { ReactNode } from "react";
import Link from "next/link";
import { ArrowRight, Calendar, Fingerprint, Sparkles, Store, User } from "lucide-react";

import { DecisionBadge, StatusPill } from "@/components/case-badges";
import { CopyId } from "@/components/copy-id";
import { DueBadge } from "@/components/due-badge";
import { ScoreMeter } from "@/components/score-meter";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, getCase } from "@/lib/api";
import { formatDateTime, formatMoney, formatValue, paymentOf, personLabel } from "@/lib/format";
import type { Thresholds } from "@/lib/score";
import { cn } from "@/lib/utils";

/** A labelled line with a leading icon: the panel's facts, one per row. */
function Line({ icon, label, children }: { icon: ReactNode; label: string; children: ReactNode }) {
  return (
    <div className="flex gap-3 rounded-md bg-muted/40 px-3 py-2.5">
      <span aria-hidden className="mt-0.5 text-muted-foreground [&_svg]:size-4">
        {icon}
      </span>
      <div className="min-w-0">
        <dt className="text-xs text-muted-foreground">{label}</dt>
        <dd className="text-sm break-words">{children}</dd>
      </div>
    </div>
  );
}

const FRAME = "rounded-lg border bg-surface";

/**
 * The selected case, analysed beside the queue (xl and up), like a preview of the case page:
 * score against the thresholds, the payment, who and where, the rules that fired, the device,
 * the AI's one-line summary (advisory) and the latest notes. Every value comes from
 * GET /v1/investigations/{id}; nothing is derived except the band.
 */
export async function CaseAnalysis({
  caseId,
  thresholds,
  me,
  emails,
  now,
}: {
  caseId: string;
  thresholds: Thresholds | null;
  me: string;
  emails: ReadonlyMap<string, string>;
  now: number;
}) {
  let detail;
  try {
    detail = await getCase(caseId);
  } catch (err) {
    if (!(err instanceof ApiError)) throw err;
    return (
      <section aria-label="Case analysis" className={cn(FRAME, "px-4 py-5 text-sm text-muted-foreground")}>
        {err.status === 404 ? "This case isn't in your tenant or no longer exists." : `The case couldn't be loaded: ${err.message}`}
      </section>
    );
  }

  const payment = paymentOf(detail.evidence);
  const rules = detail.evidence.filter((e) => e.kind === "rule_hit");
  const device = detail.evidence.find((e) => e.kind === "device_link");
  const notes = detail.actions.filter((a) => a.note).slice(-2).reverse();
  const merchant = typeof payment?.merchant === "string" ? payment.merchant : null;
  const mcc = typeof payment?.mcc === "string" ? payment.mcc : null;

  return (
    <section aria-labelledby="analysis-title" className={FRAME}>
      <div className="flex min-h-12 items-center gap-3 border-b px-4 py-2.5">
        <h2 id="analysis-title" className="text-base font-semibold">
          Case analysis
        </h2>
        <StatusPill status={detail.status} className="ml-auto" />
      </div>

      <div className="space-y-5 px-4 py-4">
        <ScoreMeter score={detail.score} thresholds={thresholds} variant="panel" />

        <dl className="grid grid-cols-2 gap-x-4 gap-y-3 border-y py-3">
          <div className="min-w-0">
            <dt className="text-xs text-muted-foreground">Amount</dt>
            <dd className="text-lg font-semibold tabular">
              {payment ? formatMoney(payment.amount_minor, payment.currency) : "—"}
            </dd>
          </div>
          <div className="min-w-0">
            <dt className="text-xs text-muted-foreground">Transaction</dt>
            <dd className="flex h-7 items-center">
              <CopyId value={detail.transaction_id} label="transaction" />
            </dd>
          </div>
          <div className="col-span-2 flex flex-wrap items-center gap-x-2 gap-y-1">
            <dt className="text-xs text-muted-foreground">Decision</dt>
            <dd className="flex flex-wrap items-center gap-2 text-sm">
              <DecisionBadge decision={detail.decision} />
              {detail.current_decision !== detail.decision ? (
                <>
                  <ArrowRight aria-hidden className="size-3.5 text-muted-foreground" />
                  <DecisionBadge decision={detail.current_decision} />
                  <span className="text-xs text-muted-foreground">by analyst</span>
                </>
              ) : null}
              <DueBadge dueAt={detail.due_at} status={detail.status} now={now} className="ml-1" />
            </dd>
          </div>
        </dl>

        <dl className="space-y-1.5">
          <Line icon={<User />} label="Customer">
            <span translate="no" className="font-mono text-code">{detail.customer_token ?? "—"}</span>
          </Line>
          <Line icon={<Store />} label="Merchant">
            <span translate="no" className="font-mono text-code">{merchant ?? "—"}</span>
            {mcc ? <span className="text-muted-foreground">, category {mcc}</span> : null}
          </Line>
          <Line icon={<Calendar />} label="Payment time">
            {detail.payment_at ? <time dateTime={detail.payment_at}>{formatDateTime(detail.payment_at)}</time> : "—"}
          </Line>
          {device ? (
            <Line icon={<Fingerprint />} label="Device">
              <span translate="no" className="font-mono text-code break-all">{formatValue(device.device_id)}</span>
              <span className="block text-xs text-muted-foreground">
                {formatValue(device.customers_30d)} customers and {formatValue(device.payments_30d)} earlier payments in 30 days,{" "}
                {formatValue(device.failed_24h)} failed in 24 h
              </span>
            </Line>
          ) : null}
        </dl>

        <div className="space-y-2">
          <h3 className="text-sm font-medium">Rule hits</h3>
          {rules.length ? (
            <ul className="flex flex-wrap gap-1.5">
              {rules.map((r) => (
                <li
                  key={r.id}
                  translate="no"
                  className="inline-flex h-7 items-center rounded-sm border bg-muted/50 px-2 font-mono text-xs"
                >
                  {formatValue(r.rule)}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No rules fired; the model score decided.</p>
          )}
        </div>

        <div className="rounded-md border border-dashed border-advisory/45 bg-advisory-soft/50 px-3 py-2.5">
          <p className="flex items-center gap-1.5 text-xs text-advisory">
            <Sparkles aria-hidden className="size-3.5" />
            AI summary, advisory only
          </p>
          <p className="mt-1 text-sm text-pretty">
            {detail.summary?.summary ?? (
              <span className="text-muted-foreground">
                {detail.status === "open" || detail.status === "summarizing" ? "Still being written." : "No summary for this case."}
              </span>
            )}
          </p>
        </div>

        <div className="space-y-2">
          <h3 className="text-sm font-medium">Latest notes</h3>
          {notes.length ? (
            <ul className="space-y-2">
              {notes.map((n, i) => (
                <li key={i} className="rounded-md border bg-muted/40 px-3 py-2">
                  <p className="line-clamp-3 text-sm break-words whitespace-pre-line">{n.note}</p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {personLabel(n.actor_id, me, emails)}
                    {n.created_at ? <>, {formatDateTime(n.created_at)}</> : null}
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No notes yet.</p>
          )}
        </div>
      </div>

      <div className="border-t px-4 py-3">
        <Link href={`/cases/${detail.id}`} className={cn(buttonVariants(), "pressable h-9 w-full")}>
          Open case
        </Link>
      </div>
    </section>
  );
}

export function CaseAnalysisSkeleton() {
  return (
    <div aria-hidden className={cn(FRAME, "space-y-5 px-4 py-4")}>
      <Skeleton className="h-5 w-32" />
      <Skeleton className="h-16" />
      <Skeleton className="h-20" />
      <div className="space-y-1.5">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-14" />
        ))}
      </div>
      <Skeleton className="h-24" />
    </div>
  );
}
