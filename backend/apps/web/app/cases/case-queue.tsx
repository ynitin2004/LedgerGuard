import Link from "next/link";
import { ChevronRight } from "lucide-react";

import { PaymentAmount, PaymentMerchant } from "@/app/cases/queue-payment";
import { DecisionBadge, PriorityMark, StatusBadge } from "@/components/case-badges";
import { formatAge, formatAgeLong, formatDateTime, shortId } from "@/lib/format";
import type { CaseListItem } from "@/lib/types";

function Assignee({ id, me }: { id: string | null; me: string }) {
  if (!id) return <span className="text-muted-foreground">Unassigned</span>;
  if (id === me) return <span className="font-medium">You</span>;
  return (
    <span translate="no" className="font-mono text-xs" title={id}>
      {shortId(id)}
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

function Age({ iso, now }: { iso: string; now: number }) {
  return (
    <time dateTime={iso} title={`Opened ${formatDateTime(iso)}`} className="tabular">
      <span aria-hidden>{formatAge(iso, now)}</span>
      <span className="sr-only">opened {formatAgeLong(iso, now)}</span>
    </time>
  );
}

function CaseLink({ item, className }: { item: CaseListItem; className?: string }) {
  return (
    <Link
      href={`/cases/${item.id}`}
      className={`row-link font-mono text-[0.8125rem] font-medium text-primary ${className ?? ""}`}
      title={`Case ${item.id}, transaction ${item.transaction_id}`}
    >
      {shortId(item.transaction_id)}
      <span className="sr-only">: open case</span>
    </Link>
  );
}

const TH = "h-10 px-3 font-medium first:pl-4 last:pr-4";
const TD = "h-12 px-3 first:pl-4 last:pr-4";

/**
 * The queue, two renderings of the same rows: a table from lg up, and a stacked list on
 * tablets and phones where nine columns can't fit. Each row is one link target (stretched
 * link), so the whole row is clickable but the tab order has one stop per case.
 */
export function CaseQueue({ items, me, now }: { items: CaseListItem[]; me: string; now: number }) {
  return (
    <>
      <table className="hidden w-full table-fixed text-sm lg:table">
        <caption className="sr-only">Investigation cases, most urgent first</caption>
        <thead className="border-b bg-muted/50 text-left text-xs text-muted-foreground">
          <tr>
            <th scope="col" className={`${TH} w-[4.75rem]`}>Priority</th>
            <th scope="col" className={`${TH} w-[7rem]`}>Transaction</th>
            <th scope="col" className={`${TH} w-[8rem] text-right`}>Amount</th>
            <th scope="col" className={`${TH} w-[8rem]`}>Merchant</th>
            <th scope="col" className={`${TH} w-[6.5rem]`}>Decision</th>
            <th scope="col" className={`${TH} w-[8.5rem]`}>Status</th>
            <th scope="col" className={TH}>
              AI summary <span className="font-normal">(advisory)</span>
            </th>
            <th scope="col" className={`${TH} w-[7rem] max-xl:hidden`}>Assignee</th>
            <th scope="col" className={`${TH} w-[4rem] text-right`}>Age</th>
            <th scope="col" className={`${TH} w-10`}>
              <span className="sr-only">Open</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr
              key={item.id}
              className="group relative border-b transition-colors duration-150 last:border-0 focus-within:bg-accent/50 hover:bg-muted/60"
            >
              <td className={TD}>
                <PriorityMark priority={item.priority} />
              </td>
              <td className={TD}>
                <CaseLink item={item} />
              </td>
              <td className={`${TD} text-right font-medium tabular`}>
                <PaymentAmount payment={item.payment} />
              </td>
              <td className={`${TD} truncate`}>
                <PaymentMerchant payment={item.payment} />
              </td>
              <td className={TD}>
                <DecisionBadge decision={item.decision} />
              </td>
              <td className={TD}>
                <StatusBadge status={item.status} />
              </td>
              <td className={`${TD} truncate`} title={item.summary?.summary}>
                <SummaryLine item={item} />
              </td>
              <td className={`${TD} truncate max-xl:hidden`}>
                <Assignee id={item.assigned_to} me={me} />
              </td>
              <td className={`${TD} text-right text-muted-foreground`}>
                <Age iso={item.created_at} now={now} />
              </td>
              <td className={TD}>
                <ChevronRight
                  aria-hidden
                  className="ml-auto size-4 text-rule-strong transition-colors duration-150 group-focus-within:text-primary group-hover:text-foreground"
                />
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <ul className="divide-y lg:hidden" aria-label="Investigation cases">
        {items.map((item) => (
          <li
            key={item.id}
            className="relative transition-colors duration-150 focus-within:bg-accent/50 hover:bg-muted/60 active:bg-muted/60"
          >
            <div className="flex gap-3 px-4 py-3.5">
              <div className="min-w-0 flex-1 space-y-1.5">
                <div className="flex items-center gap-3">
                  <PriorityMark priority={item.priority} />
                  <span className="text-base font-semibold tabular">
                    <PaymentAmount payment={item.payment} />
                  </span>
                  <span className="ml-auto text-xs text-muted-foreground">
                    <Age iso={item.created_at} now={now} />
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  <DecisionBadge decision={item.decision} />
                  <StatusBadge status={item.status} />
                  <span className="text-sm">
                    <Assignee id={item.assigned_to} me={me} />
                  </span>
                </div>
                <p className="line-clamp-2 text-sm md:line-clamp-1">
                  <SummaryLine item={item} />
                </p>
                <div className="flex items-center gap-3 text-xs text-muted-foreground">
                  <PaymentMerchant payment={item.payment} withCategory />
                  <span>
                    txn <CaseLink item={item} className="text-xs" />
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
