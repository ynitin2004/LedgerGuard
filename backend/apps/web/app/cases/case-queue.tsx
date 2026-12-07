import Link from "next/link";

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

function SummaryLine({ item }: { item: CaseListItem }) {
  if (item.summary) return <>{item.summary.summary}</>;
  return (
    <span className="text-muted-foreground italic">
      {item.status === "summarizing" || item.status === "open" ? "Summary in progress" : "No summary"}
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

/**
 * The queue, two renderings of the same rows: a table from md up, and a stacked list on
 * phones where seven columns can't fit. Each row is one link target (stretched link), so
 * the whole row is clickable but the tab order has one stop per case.
 */
export function CaseQueue({ items, me, now }: { items: CaseListItem[]; me: string; now: number }) {
  return (
    <>
      <div className="hidden overflow-hidden rounded-lg border bg-surface md:block">
        <table className="w-full table-fixed text-sm">
          <caption className="sr-only">Investigation cases, most urgent first</caption>
          <thead className="border-b bg-muted/60 text-left text-xs text-muted-foreground">
            <tr>
              <th scope="col" className="w-[4.5rem] px-3 py-2 font-medium">Priority</th>
              <th scope="col" className="w-[7.5rem] px-3 py-2 font-medium">Transaction</th>
              <th scope="col" className="w-[6.5rem] px-3 py-2 font-medium">Decision</th>
              <th scope="col" className="w-[8.5rem] px-3 py-2 font-medium">Status</th>
              <th scope="col" className="px-3 py-2 font-medium">AI summary <span className="font-normal">(advisory)</span></th>
              <th scope="col" className="w-[7rem] px-3 py-2 font-medium max-lg:hidden">Assignee</th>
              <th scope="col" className="w-[4rem] px-3 py-2 text-right font-medium">Age</th>
            </tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr
                key={item.id}
                className="relative border-b transition-colors duration-150 last:border-0 focus-within:bg-accent/60 hover:bg-muted/70"
              >
                <td className="px-3 py-2.5">
                  <PriorityMark priority={item.priority} />
                </td>
                <td className="px-3 py-2.5">
                  <Link
                    href={`/cases/${item.id}`}
                    className="font-mono text-[0.8125rem] font-medium text-primary outline-none after:absolute after:inset-0 after:content-[''] focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-ring"
                    title={`Case ${item.id}, transaction ${item.transaction_id}`}
                  >
                    {shortId(item.transaction_id)}
                    <span className="sr-only">: open case</span>
                  </Link>
                </td>
                <td className="px-3 py-2.5">
                  <DecisionBadge decision={item.decision} />
                </td>
                <td className="px-3 py-2.5">
                  <StatusBadge status={item.status} />
                </td>
                <td className="truncate px-3 py-2.5" title={item.summary?.summary}>
                  <SummaryLine item={item} />
                </td>
                <td className="truncate px-3 py-2.5 max-lg:hidden">
                  <Assignee id={item.assigned_to} me={me} />
                </td>
                <td className="px-3 py-2.5 text-right text-muted-foreground">
                  <Age iso={item.created_at} now={now} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <ul className="divide-y overflow-hidden rounded-lg border bg-surface md:hidden" aria-label="Investigation cases">
        {items.map((item) => (
          <li key={item.id} className="relative transition-colors duration-150 focus-within:bg-accent/60 active:bg-muted/70">
            <div className="space-y-1.5 px-4 py-3">
              <div className="flex items-center gap-2">
                <PriorityMark priority={item.priority} />
                <DecisionBadge decision={item.decision} />
                <StatusBadge status={item.status} className="text-xs" />
                <span className="ml-auto text-xs text-muted-foreground">
                  <Age iso={item.created_at} now={now} />
                </span>
              </div>
              <p className="line-clamp-2 text-sm">
                <SummaryLine item={item} />
              </p>
              <div className="flex items-center gap-3 text-xs text-muted-foreground">
                <Link
                  href={`/cases/${item.id}`}
                  className="font-mono font-medium text-primary outline-none after:absolute after:inset-0 after:content-[''] focus-visible:after:outline-2 focus-visible:after:-outline-offset-2 focus-visible:after:outline-ring"
                >
                  txn {shortId(item.transaction_id)}
                  <span className="sr-only">: open case</span>
                </Link>
                <span>
                  <Assignee id={item.assigned_to} me={me} />
                </span>
              </div>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
