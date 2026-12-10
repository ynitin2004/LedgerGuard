import type { ReactNode } from "react";
import { History, Network } from "lucide-react";

import { ConnectionGraph } from "@/app/cases/[id]/connection-graph";
import { DecisionBadge } from "@/components/case-badges";
import { Panel, PanelHeader } from "@/components/panel";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, getRelated } from "@/lib/api";
import { ACTION_LABEL, formatDateTime, formatMoney, formatValue, personLabel } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { CaseDetail, RelatedGraph } from "@/lib/types";

interface Entry {
  t: number | null;
  key: string;
  kind: "payment" | "prior" | "opened" | "action";
  title: ReactNode;
  meta: ReactNode;
  tone: string;
}

/**
 * Everything around this payment in time, newest first: the analysts' actions, the case
 * opening, this payment, and the customer's earlier payments from the evidence. An earlier
 * payment's time is the payment time minus its recorded `minutes_before`.
 */
function timeline(detail: CaseDetail, me: string, emails: ReadonlyMap<string, string>): Entry[] {
  const paidAt = detail.payment_at ? Date.parse(detail.payment_at) : null;
  const payment = detail.evidence.find((e) => e.kind === "payment");
  const out: Entry[] = [];

  for (const [i, a] of detail.actions.entries()) {
    out.push({
      t: a.created_at ? Date.parse(a.created_at) : null,
      key: `action-${i}`,
      kind: "action",
      title: (
        <>
          {ACTION_LABEL[a.action]} <span className="font-normal text-muted-foreground">by {personLabel(a.actor_id, me, emails)}</span>
        </>
      ),
      meta: a.created_at ? formatDateTime(a.created_at) : "Time not recorded",
      tone: a.action === "approve" ? "bg-approve" : a.action === "decline" || a.action === "escalate" ? "bg-decline" : "bg-primary",
    });
  }
  out.push({
    t: Date.parse(detail.created_at),
    key: "opened",
    kind: "opened",
    title: "Case opened",
    meta: formatDateTime(detail.created_at),
    tone: "bg-foreground",
  });
  out.push({
    t: paidAt,
    key: "payment",
    kind: "payment",
    title: (
      <span className="inline-flex flex-wrap items-center gap-2">
        This payment, {payment ? formatMoney(payment.amount_minor, payment.currency) : "amount unavailable"}
        <DecisionBadge decision={detail.decision} />
      </span>
    ),
    meta: (
      <>
        {detail.payment_at ? formatDateTime(detail.payment_at) : "Time not recorded"}
        {typeof payment?.merchant === "string" ? <>, <span className="font-mono">{payment.merchant}</span></> : null}
      </>
    ),
    tone: "bg-review",
  });
  for (const p of detail.evidence.filter((e) => e.kind === "prior_payment")) {
    const mins = typeof p.minutes_before === "number" ? p.minutes_before : null;
    const t = paidAt !== null && mins !== null ? paidAt - mins * 60_000 : null;
    out.push({
      t,
      key: p.id,
      kind: "prior",
      title: (
        <>
          Earlier payment, {formatMoney(p.amount_minor, p.currency)}{" "}
          <span className="font-normal text-muted-foreground">{formatValue(p.status)}</span>
        </>
      ),
      meta: (
        <>
          {t !== null ? formatDateTime(new Date(t).toISOString()) : "Time not recorded"}
          {typeof p.merchant === "string" ? <>, <span className="font-mono">{p.merchant}</span></> : null}
        </>
      ),
      tone: "bg-chart-neutral",
    });
  }
  // Newest first; entries without a time keep their place at the end.
  return out.toSorted((a, b) => (b.t ?? -Infinity) - (a.t ?? -Infinity));
}

const ITEM =
  "relative pb-5 pl-6 last:pb-0 before:absolute before:top-[15px] before:bottom-[-7px] before:left-[3.5px] before:w-px before:bg-border last:before:hidden";

function Timeline({ entries }: { entries: Entry[] }) {
  return (
    <ol className="px-4 py-4 sm:px-5">
      {entries.map((e) => (
        <li key={e.key} className={ITEM}>
          <span aria-hidden className={cn("absolute top-[7px] left-0 size-2 rounded-full ring-2 ring-surface", e.tone)} />
          <p className={cn("text-sm", e.kind === "payment" ? "font-semibold" : "font-medium")}>{e.title}</p>
          <p className="text-xs text-muted-foreground">{e.meta}</p>
        </li>
      ))}
    </ol>
  );
}

async function GraphPanel({ caseId }: { caseId: string }) {
  let graph: RelatedGraph;
  try {
    graph = await getRelated(caseId);
  } catch (err) {
    if (!(err instanceof ApiError)) throw err;
    return <p className="px-4 py-5 text-sm text-muted-foreground sm:px-5">The related entities couldn&apos;t be loaded: {err.message}</p>;
  }
  const until = formatDateTime(graph.window.until);
  if (graph.edges.length === 0) {
    return (
      <p className="px-4 py-5 text-sm text-muted-foreground sm:px-5">
        No device was seen for this customer in the {graph.window.days} days up to {until}, so there is nothing to link.
      </p>
    );
  }
  return (
    <div className="space-y-3 px-4 py-4 sm:px-5">
      <ConnectionGraph graph={graph} />
      <p className="text-xs text-muted-foreground">
        Same API client, {graph.window.days} days up to {until}. Counts include this payment.
        {graph.truncated ? " Cut at 10 devices and 25 other customers per device." : ""}
      </p>
    </div>
  );
}

export function GraphSkeleton() {
  return (
    <div className="space-y-3 px-4 py-4 sm:px-5" aria-hidden>
      <Skeleton className="h-8 w-full" />
      <Skeleton className="h-[22rem] sm:h-[26rem]" />
    </div>
  );
}

/**
 * The Related view (reference 2): a timeline beside the connection graph. The graph comes
 * from GET /v1/investigations/{id}/related (M11), streamed in its own boundary.
 */
export function Related({
  detail,
  me,
  emails,
  graph,
}: {
  detail: CaseDetail;
  me: string;
  emails: ReadonlyMap<string, string>;
  graph: ReactNode;
}) {
  return (
    <div className="grid gap-6 2xl:grid-cols-[20rem_minmax(0,1fr)] 2xl:items-start [&>*]:min-w-0">
      <Panel aria-labelledby="timeline-title" className="order-2 2xl:order-1">
        <PanelHeader id="timeline-title" icon={<History />} title="Timeline" aside="Newest first" />
        <Timeline entries={timeline(detail, me, emails)} />
      </Panel>
      <Panel aria-labelledby="graph-title" className="order-1 2xl:order-2">
        <PanelHeader id="graph-title" icon={<Network />} title="Connection graph" aside="Customer, devices, customers on those devices" />
        {graph}
      </Panel>
    </div>
  );
}

export { GraphPanel };
