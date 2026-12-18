import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { Inbox } from "lucide-react";

import { loadAnalysisAction } from "@/app/cases/analysis-action";
import { AnalysisSlot } from "@/app/cases/analysis-slot";
import { CaseAnalysisSkeleton } from "@/app/cases/case-analysis";
import { QUEUE_TABS, QueueTabs, apiQuery, parseFilters, queueHref, type QueueFilters } from "@/app/cases/queue-filters";
import { QueueSkeleton } from "@/app/cases/queue-skeleton";
import { QueueView } from "@/app/cases/queue-view";
import { LiveQueue } from "@/components/demo/live-queue";
import { ApiUnreachable, GenericError, NoAccess, StateMessage } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { ApiError, getAnalysts, getCaseCounts, getDemoStatus, getRiskConfig, listCases } from "@/lib/api";
import { dueState } from "@/lib/case-state";
import { STATUS_LABEL } from "@/lib/format";
import type { Thresholds } from "@/lib/score";
import { requireAnalyst } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { AnalystEntry, CaseListItem, CasePage, CaseStatus, DemoStatus } from "@/lib/types";

export const metadata: Metadata = { title: "Case queue" };

const PAGE_SIZE = 25;

type QueueResult = { ok: true; page: CasePage; now: number } | { ok: false; error: ApiError };

async function loadQueue(filters: QueueFilters): Promise<QueueResult> {
  try {
    const page = await listCases({ ...apiQuery(filters), limit: PAGE_SIZE });
    // Ages and due times are measured against the moment the page was fetched (request time).
    return { ok: true, page, now: Date.now() };
  } catch (err) {
    if (err instanceof ApiError) return { ok: false, error: err };
    throw err;
  }
}

/** Side data the queue can live without: bands need thresholds, names need the directory. */
async function optional<T>(load: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await load();
  } catch (err) {
    if (err instanceof ApiError) return fallback;
    throw err;
  }
}

function emptyCopy(filters: QueueFilters): { title: string; body: string } {
  if (filters.cursor) return { title: "No more cases", body: "This is the end of the queue." };
  if (filters.status) {
    return { title: `No ${STATUS_LABEL[filters.status].toLowerCase()} cases here`, body: "Try another status, priority or tab." };
  }
  if (filters.priority) return { title: `No P${filters.priority} cases here`, body: "Try another priority or tab." };
  switch (filters.tab) {
    case "all":
      return { title: "The queue is empty", body: "Cases open here when the engine declines a payment or sends it to review." };
    case "escalated":
      return { title: "No escalated cases", body: "Cases appear here when an analyst escalates them to an admin." };
    case "approved":
      return { title: "No approved cases", body: "Cases appear here when an analyst approves a payment the engine held." };
    default: {
      const label = QUEUE_TABS.find((t) => t.key === filters.tab)?.label.toLowerCase() ?? "";
      return { title: `No ${label} cases`, body: "Try another tab." };
    }
  }
}

/** Overdue and due-within-the-hour among the loaded cases (the API has no due-time count). */
function DueStrip({ items, now }: { items: CaseListItem[]; now: number }) {
  let overdue = 0;
  let soon = 0;
  for (const i of items) {
    const s = dueState(i.due_at, i.status, now);
    if (s.kind === "overdue") overdue++;
    else if (s.kind === "soon") soon++;
  }
  return (
    <p
      className="flex flex-wrap items-center gap-x-5 gap-y-1 text-sm"
      title="Counted over the cases loaded on this page"
    >
      <span className="inline-flex items-center gap-2">
        <span aria-hidden className={cn("size-1.5 rounded-full", overdue ? "bg-decline" : "bg-rule-strong")} />
        <span className="text-muted-foreground">Overdue</span>
        <span className={cn("font-mono font-medium tabular", overdue ? "text-decline" : "text-foreground")}>{overdue}</span>
      </span>
      <span className="inline-flex items-center gap-2">
        <span aria-hidden className={cn("size-1.5 rounded-full", soon ? "bg-review" : "bg-rule-strong")} />
        <span className="text-muted-foreground">Due within 1 h</span>
        <span className={cn("font-mono font-medium tabular", soon ? "text-review" : "text-foreground")}>{soon}</span>
      </span>
      <span className="text-xs text-muted-foreground">on this page</span>
    </p>
  );
}

function Pagination({ filters, count, next }: { filters: QueueFilters; count: number; next: string | null }) {
  const base = { tab: filters.tab, status: filters.status, priority: filters.priority };
  const label = !filters.cursor
    ? next
      ? `First ${count} cases, most urgent first`
      : `${count} ${count === 1 ? "case" : "cases"}`
    : next
      ? `${count} cases on this page`
      : `${count} ${count === 1 ? "case" : "cases"}, end of the queue`;
  return (
    <nav aria-label="Pagination" className="flex min-h-12 items-center gap-3 border-t bg-muted/20 px-4 py-2">
      <p className="text-xs text-muted-foreground tabular">{label}</p>
      <p aria-hidden className="hidden text-xs text-muted-foreground xl:block">
        <kbd className="rounded-sm border px-1 font-mono">j</kbd> <kbd className="rounded-sm border px-1 font-mono">k</kbd> move ·{" "}
        <kbd className="rounded-sm border px-1 font-mono">o</kbd> open
      </p>
      <div className="ml-auto flex gap-2">
        {filters.cursor ? (
          <Link href={queueHref(base)} className={cn(buttonVariants({ variant: "ghost", className: "pressable h-10 sm:h-8" }))}>
            First page
          </Link>
        ) : null}
        {next ? (
          <Link
            href={queueHref({ ...base, cursor: next })}
            className={cn(buttonVariants({ variant: "outline", className: "pressable h-10 sm:h-8" }))}
          >
            Next page
          </Link>
        ) : null}
      </div>
    </nav>
  );
}

async function Queue({ searchParams }: { searchParams: PageProps<"/cases">["searchParams"] }) {
  const [analyst, sp] = await Promise.all([requireAnalyst(), searchParams]);
  if (!analyst.role) return <NoAccess email={analyst.email} />;

  const filters = parseFilters(sp);
  const [result, config, analysts, counts, demo] = await Promise.all([
    loadQueue(filters),
    optional(getRiskConfig, null),
    optional(getAnalysts, [] as AnalystEntry[]),
    optional(getCaseCounts, null as Partial<Record<CaseStatus, number>> | null),
    optional(getDemoStatus, null as DemoStatus | null),
  ]);
  const tabs = <QueueTabs filters={filters} counts={counts} />;
  // Users with a demo merchant get a live queue while its traffic runs; everyone else nothing.
  const live = demo ? <LiveQueue running={demo.running} /> : null;

  if (!result.ok) {
    const { error } = result;
    if (error.status === 403) return <NoAccess email={analyst.email} />;
    return (
      <div className="space-y-4">
        {tabs}
        {error.status === 503 ? (
          <ApiUnreachable
            what="the case queue"
            action={
              <Link href={queueHref(filters)} className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
                Try again
              </Link>
            }
          />
        ) : (
          <GenericError
            message={`The case queue couldn't be loaded: ${error.message}`}
            action={
              <Link href="/cases" className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
                Back to the first page
              </Link>
            }
          />
        )}
      </div>
    );
  }

  const { now, page } = result;
  const { items, next_cursor } = page;

  if (items.length === 0) {
    const copy = emptyCopy(filters);
    const filtered = filters.tab !== "all" || filters.status || filters.priority || filters.cursor;
    return (
      <div className="space-y-4">
        {live}
        {tabs}
        <StateMessage
          icon={<Inbox />}
          title={copy.title}
          role="status"
          action={
            filtered ? (
              <Link href="/cases" className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
                Show all cases
              </Link>
            ) : undefined
          }
        >
          {copy.body}
        </StateMessage>
      </div>
    );
  }

  const thresholds: Thresholds | null = config?.thresholds ?? null;
  const emails = Object.fromEntries(analysts.filter((a) => a.email).map((a) => [a.user_id, a.email as string]));
  // The preview shows the case in the URL, or the first row so the column is never empty.
  const selected = filters.selected ?? items[0].id;
  const pageFilters = { tab: filters.tab, status: filters.status, priority: filters.priority, cursor: filters.cursor };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <DueStrip items={items} now={now} />
        {live}
      </div>
      {tabs}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_20rem] xl:items-start 2xl:grid-cols-[minmax(0,1fr)_24rem]">
        <QueueView
          items={items}
          ctx={{ me: analyst.userId, now, thresholds, emails, filters: pageFilters, selected }}
          footer={<Pagination filters={filters} count={items.length} next={next_cursor} />}
        />
        {/* Below xl the row opens the case page instead: the preview is hidden and never fetched. */}
        <div className="hidden xl:sticky xl:top-[4.5rem] xl:mt-12 xl:block">
          <AnalysisSlot caseId={selected} fallback={<CaseAnalysisSkeleton />} loadAction={loadAnalysisAction} />
        </div>
      </div>
    </div>
  );
}

export default function CasesPage({ searchParams }: PageProps<"/cases">) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <h1 className="text-xl font-semibold tracking-tight">Case queue</h1>
        <p className="text-sm text-muted-foreground">P1 first, then newest</p>
      </div>
      <Suspense fallback={<QueueSkeleton />}>
        <Queue searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
