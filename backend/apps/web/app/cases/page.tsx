import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { Inbox } from "lucide-react";

import { loadAnalysisAction } from "@/app/cases/analysis-action";
import { AnalysisSlot } from "@/app/cases/analysis-slot";
import { CaseAnalysisSkeleton } from "@/app/cases/case-analysis";
import { CaseQueue } from "@/app/cases/case-queue";
import { QUEUE_TABS, QueueTabs, apiQuery, parseFilters, queueHref, type QueueFilters } from "@/app/cases/queue-filters";
import { QueueSkeleton } from "@/app/cases/queue-skeleton";
import { ApiUnreachable, GenericError, NoAccess, StateMessage } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { ApiError, getAnalysts, getRiskConfig, listCases } from "@/lib/api";
import { emailMap, STATUS_LABEL } from "@/lib/format";
import type { Thresholds } from "@/lib/score";
import { requireAnalyst } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { AnalystEntry, CasePage } from "@/lib/types";

export const metadata: Metadata = { title: "Cases" };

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

/** Side data the queue can live without: the band needs thresholds, names need the directory. */
async function optional<T>(load: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await load();
  } catch (err) {
    if (err instanceof ApiError) return fallback;
    throw err;
  }
}

function pageLabel(count: number, later: boolean, more: boolean): string {
  const cases = `${count} ${count === 1 ? "case" : "cases"}`;
  if (!later && !more) return cases;
  if (!later) return `First ${cases}`;
  return more ? `${cases} on this page` : `${cases}, end of the queue`;
}

function emptyCopy(filters: QueueFilters): { title: string; body: string } {
  if (filters.cursor) return { title: "No more cases", body: "This is the end of the queue." };
  if (filters.status) {
    return { title: `No ${STATUS_LABEL[filters.status].toLowerCase()} cases`, body: "Try another status or tab." };
  }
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

async function Queue({ searchParams }: { searchParams: PageProps<"/cases">["searchParams"] }) {
  const [analyst, sp] = await Promise.all([requireAnalyst(), searchParams]);
  if (!analyst.role) return <NoAccess email={analyst.email} />;

  const filters = parseFilters(sp);
  const [result, config, analysts] = await Promise.all([
    loadQueue(filters),
    optional(getRiskConfig, null),
    optional(getAnalysts, [] as AnalystEntry[]),
  ]);
  const tabs = <QueueTabs filters={filters} />;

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
    const filtered = filters.tab !== "all" || filters.status || filters.cursor;
    return (
      <div className="space-y-4">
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
  const emails = emailMap(analysts);
  // The panel shows the case in the URL, or the first row so the column is never empty.
  const selected = filters.selected ?? items[0].id;
  const pageFilters = { tab: filters.tab, status: filters.status, cursor: filters.cursor };

  return (
    <div className="space-y-4">
      {tabs}
      <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem] xl:items-start 2xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="min-w-0 overflow-hidden rounded-lg border bg-surface">
          <CaseQueue
            items={items}
            me={analyst.userId}
            now={now}
            thresholds={thresholds}
            emails={emails}
            filters={pageFilters}
            selected={selected}
          />
          <nav aria-label="Pagination" className="flex min-h-12 items-center gap-3 border-t bg-muted/30 px-4 py-2">
            <p className="text-xs text-muted-foreground tabular" aria-live="polite">
              {pageLabel(items.length, Boolean(filters.cursor), Boolean(next_cursor))}
            </p>
            <div className="ml-auto flex gap-2">
              {filters.cursor ? (
                <Link
                  href={queueHref({ tab: filters.tab, status: filters.status })}
                  className={cn(buttonVariants({ variant: "ghost", className: "pressable h-10 sm:h-8" }))}
                >
                  First page
                </Link>
              ) : null}
              {next_cursor ? (
                <Link
                  href={queueHref({ tab: filters.tab, status: filters.status, cursor: next_cursor })}
                  className={cn(buttonVariants({ variant: "outline", className: "pressable h-10 sm:h-8" }))}
                >
                  Next page
                </Link>
              ) : null}
            </div>
          </nav>
        </div>
        {/* Below xl the row opens the case page instead: the panel is hidden and never fetched. */}
        <div className="hidden xl:sticky xl:top-8 xl:block">
          <AnalysisSlot caseId={selected} fallback={<CaseAnalysisSkeleton />} loadAction={loadAnalysisAction} />
        </div>
      </div>
    </div>
  );
}

export default function CasesPage({ searchParams }: PageProps<"/cases">) {
  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold tracking-tight">Case queue</h1>
        <p className="text-sm text-muted-foreground">
          Payments the engine declined or sent to review. Most urgent first, then oldest.
        </p>
      </div>
      <Suspense fallback={<QueueSkeleton />}>
        <Queue searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
