import Link from "next/link";

import { AdvisoryBadge } from "@/components/advisory";
import { DecisionBadge, StatusPill } from "@/components/case-badges";
import { CopyId } from "@/components/copy-id";
import { DueBadge } from "@/components/due-badge";
import { ScoreMeter } from "@/components/score-meter";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, getCase } from "@/lib/api";
import { formatAmountCode, formatDateTime, formatValue, mccLabel, paymentOf, personLabel } from "@/lib/format";
import type { Thresholds } from "@/lib/score";
import { cn } from "@/lib/utils";

const FRAME = "rounded-lg border bg-surface";
const LABEL = "text-xs font-medium text-muted-foreground";

/**
 * The selected case beside the queue (xl and up): a preview of the case page. Identity and
 * state, the payment, the score against the served cut-offs, the rules that fired in plain
 * English, the start of the AI summary (advisory) and the way into the case. Every value
 * comes from GET /v1/investigations/{id}; rule descriptions from GET /v1/risk/config.
 */
export async function CaseAnalysis({
  caseId,
  thresholds,
  rules,
  me,
  emails,
  now,
}: {
  caseId: string;
  thresholds: Thresholds | null;
  /** Rule code -> plain-English description, from the served rules. */
  rules: Record<string, string>;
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
      <section aria-label="Case preview" className={cn(FRAME, "px-4 py-5 text-sm text-muted-foreground")}>
        {err.status === 404 ? "This case isn't in your tenant or no longer exists." : `The case couldn't be loaded: ${err.message}`}
      </section>
    );
  }

  const payment = paymentOf(detail.evidence);
  const hits = detail.evidence.filter((e) => e.kind === "rule_hit");
  const merchant = typeof payment?.merchant === "string" ? payment.merchant : null;
  const mcc = typeof payment?.mcc === "string" ? payment.mcc : null;
  const overriddenFrom = detail.current_decision !== detail.decision ? detail.decision : undefined;
  const owner = detail.assigned_to ? personLabel(detail.assigned_to, me, emails) : null;
  const pending = detail.status === "open" || detail.status === "summarizing";

  return (
    <section aria-labelledby="preview-title" className={FRAME}>
      <div className="flex h-12 items-center gap-2 border-b px-4">
        <h2 id="preview-title" className="text-sm font-semibold">
          Case preview
        </h2>
        <span className="ml-auto text-primary">
          <CopyId value={detail.id} label="case" />
        </span>
      </div>

      <div className="space-y-5 px-4 py-4">
        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-1.5">
            <DecisionBadge decision={detail.current_decision} overriddenFrom={overriddenFrom} />
            <StatusPill status={detail.status} />
          </div>
          <div>
            <p className="font-mono text-xl font-medium tracking-tight tabular">
              {payment ? formatAmountCode(payment.amount_minor, payment.currency) : "—"}
            </p>
            <p className="mt-1 truncate text-sm" title={[merchant, mccLabel(mcc)].filter(Boolean).join(" · ")}>
              <span translate="no" className="font-mono text-code">{merchant ?? "—"}</span>
              {mcc ? <span className="text-muted-foreground"> · {mccLabel(mcc)}</span> : null}
            </p>
            <p translate="no" className="truncate font-mono text-xs text-muted-foreground">
              {detail.customer_token ?? "no customer token"}
            </p>
          </div>
          <dl className="grid grid-cols-2 gap-3 text-sm">
            <div className="min-w-0">
              <dt className={LABEL}>Due</dt>
              <dd className="mt-0.5">
                <DueBadge dueAt={detail.due_at} status={detail.status} now={now} compact />
              </dd>
            </div>
            <div className="min-w-0">
              <dt className={LABEL}>Owner</dt>
              <dd className={cn("mt-0.5 truncate", !owner && "text-muted-foreground")} title={detail.assigned_to ?? undefined}>
                {owner ?? "Unassigned"}
              </dd>
            </div>
            <div className="col-span-2 min-w-0">
              <dt className={LABEL}>Payment time</dt>
              <dd className="mt-0.5">
                {detail.payment_at ? <time dateTime={detail.payment_at}>{formatDateTime(detail.payment_at)}</time> : "—"}
              </dd>
            </div>
          </dl>
        </div>

        <div className="space-y-2 border-t pt-4">
          <h3 className={LABEL}>Risk score</h3>
          <ScoreMeter score={detail.score} thresholds={thresholds} variant="panel" />
        </div>

        <div className="space-y-2 border-t pt-4">
          <h3 className={cn(LABEL, "flex items-center gap-2")}>
            Triggered reasons
            <span className="rounded-sm bg-muted px-1.5 font-mono text-2xs text-muted-foreground tabular">{hits.length}</span>
          </h3>
          {hits.length ? (
            <ul className="space-y-2.5">
              {hits.map((r) => {
                const code = formatValue(r.rule);
                return (
                  <li key={r.id} className="flex gap-2.5">
                    <span aria-hidden className="mt-2 size-1.5 shrink-0 rounded-full bg-review" />
                    <div className="min-w-0">
                      <p translate="no" className="font-mono text-xs font-medium">{code}</p>
                      <p className="text-sm text-muted-foreground">{rules[code] ?? "No description served for this rule."}</p>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No rules fired; the model score decided.</p>
          )}
        </div>

        <div className="space-y-2 border-t pt-4">
          <AdvisoryBadge model={detail.summary ? detail.llm_model : null} />
          <p className="line-clamp-4 text-sm text-pretty">
            {detail.summary?.summary ?? (
              <span className="text-muted-foreground">
                {pending ? "The summary is still being written." : "No AI summary for this case."}
              </span>
            )}
          </p>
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
      <div className="space-y-2">
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-7 w-48" />
        <Skeleton className="h-4 w-56" />
      </div>
      <Skeleton className="h-20" />
      <div className="space-y-2">
        {[0, 1, 2].map((i) => (
          <Skeleton key={i} className="h-10" />
        ))}
      </div>
      <Skeleton className="h-24" />
      <Skeleton className="h-9" />
    </div>
  );
}
