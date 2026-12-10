import Link from "next/link";
import { ArrowUpRight, ChevronRight } from "lucide-react";

import { PaymentAmount, PaymentMerchant } from "@/app/cases/queue-payment";
import { queueHref, type QueueFilters } from "@/app/cases/queue-filters";
import { DecisionBadge, PriorityMark, StatusBadge } from "@/components/case-badges";
import { DueBadge } from "@/components/due-badge";
import { ScoreMeter } from "@/components/score-meter";
import { personLabel, shortId } from "@/lib/format";
import type { Thresholds } from "@/lib/score";
import { cn } from "@/lib/utils";
import type { CaseListItem } from "@/lib/types";

interface RowContext {
  me: string;
  now: number;
  thresholds: Thresholds | null;
  emails: ReadonlyMap<string, string>;
  filters: QueueFilters;
  selected?: string;
}

function Assignee({ id, ctx }: { id: string | null; ctx: RowContext }) {
  if (!id) return <span className="text-muted-foreground">Unassigned</span>;
  const label = personLabel(id, ctx.me, ctx.emails);
  return (
    <span className={cn("truncate", id === ctx.me && "font-medium")} title={id}>
      {label}
    </span>
  );
}

/** The advisory one-liner, or where it is: being written (live dot) or not coming. */
function SummaryLine({ item }: { item: CaseListItem }) {
  if (item.summary) return <>{item.summary.summary}</>;
  const pending = item.status === "summarizing" || item.status === "open";
  return (
    <span className="inline-flex items-center gap-2 text-muted-foreground">
      {pending ? (
        <>
          <span aria-hidden className="size-1.5 shrink-0 animate-pulse rounded-full bg-advisory/70" />
          {item.status === "summarizing" ? "Writing summary…" : "Summary queued"}
        </>
      ) : (
        "No summary"
      )}
    </span>
  );
}

const TH = "h-10 px-3 font-medium first:pl-4 last:pr-4";
const TD = "px-3 py-2 first:pl-4 last:pr-4";

/**
 * The queue, two renderings of the same rows: a table from lg up, and a stacked list on
 * tablets and phones. Each row is one stretched link, so the tab order has one stop per case.
 * From xl the row selects the case into the analysis panel beside the table (`?case=`), and a
 * separate icon link opens the case page; below xl the row opens the case page directly.
 */
export function CaseQueue({ items, ...ctx }: { items: CaseListItem[] } & RowContext) {
  return (
    <>
      <table className="hidden w-full table-fixed text-sm lg:table">
        <caption className="sr-only">Investigation cases, most urgent first</caption>
        <thead className="border-b bg-muted/50 text-left text-xs text-muted-foreground">
          <tr>
            <th scope="col" className={`${TH} w-[3.75rem]`}>Pri.</th>
            <th scope="col" className={TH}>Payment</th>
            <th scope="col" className={`${TH} w-[9.75rem]`}>Score</th>
            <th scope="col" className={`${TH} w-[6.5rem]`}>Decision</th>
            <th scope="col" className={`${TH} w-[8.75rem]`}>Status</th>
            <th scope="col" className={`${TH} w-[6.25rem] text-right`}>Due</th>
            <th scope="col" className={`${TH} w-11`}>
              <span className="sr-only">Open</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => {
            const selected = ctx.selected === item.id;
            return (
              <tr
                key={item.id}
                className={cn(
                  "group relative border-b transition-colors duration-150 last:border-0 focus-within:bg-accent/40 hover:bg-muted/60",
                  selected && "xl:bg-accent/40 xl:shadow-[inset_2px_0_0_var(--primary)]",
                )}
              >
                <td className={TD}>
                  <PriorityMark priority={item.priority} />
                </td>
                <td className={cn(TD, "min-w-0")}>
                  <span className="block font-medium whitespace-nowrap tabular">
                    <PaymentAmount payment={item.payment} />
                  </span>
                  <span className="mt-0.5 flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
                    {/* Row target, xl and up: show this case in the analysis panel. */}
                    <Link
                      href={queueHref({ ...ctx.filters, selected: item.id })}
                      scroll={false}
                      aria-current={selected ? "true" : undefined}
                      className="row-link hidden shrink-0 font-mono whitespace-nowrap text-primary xl:inline"
                      title={`Case ${item.id}, transaction ${item.transaction_id}`}
                    >
                      {shortId(item.transaction_id)}
                      <span className="sr-only">: show analysis</span>
                    </Link>
                    {/* Row target below xl: the case page. */}
                    <Link
                      href={`/cases/${item.id}`}
                      className="row-link shrink-0 font-mono whitespace-nowrap text-primary xl:hidden"
                      title={`Case ${item.id}, transaction ${item.transaction_id}`}
                    >
                      {shortId(item.transaction_id)}
                      <span className="sr-only">: open case</span>
                    </Link>
                    <span className="min-w-0 truncate" title={item.payment?.merchant ?? undefined}>
                      <PaymentMerchant payment={item.payment} small />
                    </span>
                  </span>
                </td>
                <td className={TD}>
                  <ScoreMeter score={item.score} thresholds={ctx.thresholds} />
                </td>
                <td className={TD}>
                  <DecisionBadge decision={item.current_decision} />
                  {item.current_decision !== item.decision ? (
                    <span className="mt-1 block text-xs text-muted-foreground">by analyst</span>
                  ) : null}
                </td>
                <td className={cn(TD, "min-w-0")}>
                  <StatusBadge status={item.status} />
                  <span className="mt-0.5 flex min-w-0 text-xs">
                    <Assignee id={item.assigned_to} ctx={ctx} />
                  </span>
                </td>
                <td className={cn(TD, "text-right")}>
                  <DueBadge dueAt={item.due_at} status={item.status} now={ctx.now} compact />
                </td>
                <td className={cn(TD, "text-right")}>
                  <Link
                    href={`/cases/${item.id}`}
                    className="relative z-10 hidden size-8 place-items-center rounded-md text-muted-foreground transition-colors duration-150 hover:bg-surface-raised hover:text-foreground xl:inline-grid"
                    title="Open the case page"
                  >
                    <ArrowUpRight aria-hidden className="size-4" />
                    <span className="sr-only">Open case {shortId(item.transaction_id)}</span>
                  </Link>
                  <ChevronRight
                    aria-hidden
                    className="ml-auto size-4 text-rule-strong transition-colors duration-150 group-focus-within:text-primary group-hover:text-foreground xl:hidden"
                  />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>

      <ul className="divide-y lg:hidden" aria-label="Investigation cases">
        {items.map((item) => (
          <li
            key={item.id}
            className="relative transition-colors duration-150 focus-within:bg-accent/50 hover:bg-muted/60 active:bg-muted/60"
          >
            <div className="flex gap-3 px-4 py-3.5">
              <div className="min-w-0 flex-1 space-y-2">
                <div className="flex items-center gap-3">
                  <PriorityMark priority={item.priority} />
                  <span className="text-base font-semibold tabular">
                    <PaymentAmount payment={item.payment} />
                  </span>
                  <span className="ml-auto text-xs">
                    <DueBadge dueAt={item.due_at} status={item.status} now={ctx.now} compact />
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                  <DecisionBadge decision={item.current_decision} />
                  <ScoreMeter score={item.score} thresholds={ctx.thresholds} />
                  <StatusBadge status={item.status} />
                </div>
                <p className="line-clamp-2 text-sm md:line-clamp-1">
                  <SummaryLine item={item} />
                </p>
                <div className="flex min-w-0 items-center gap-3 text-xs text-muted-foreground">
                  <PaymentMerchant payment={item.payment} withCategory small />
                  <Link
                    href={`/cases/${item.id}`}
                    className="row-link font-mono text-primary"
                    title={`Case ${item.id}, transaction ${item.transaction_id}`}
                  >
                    txn {shortId(item.transaction_id)}
                    <span className="sr-only">: open case</span>
                  </Link>
                  <span className="ml-auto flex min-w-0 shrink">
                    <Assignee id={item.assigned_to} ctx={ctx} />
                  </span>
                </div>
              </div>
              <ChevronRight aria-hidden className="size-4 shrink-0 self-center text-rule-strong" />
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
