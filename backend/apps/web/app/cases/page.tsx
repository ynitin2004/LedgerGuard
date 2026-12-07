import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { Inbox } from "lucide-react";

import { CaseQueue } from "@/app/cases/case-queue";
import { QueueFilterBar, parseFilters, queueHref, type QueueFilters } from "@/app/cases/queue-filters";
import { QueueSkeleton } from "@/app/cases/queue-skeleton";
import { ApiUnreachable, GenericError, NoAccess, StateMessage } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { ApiError, listCases } from "@/lib/api";
import { requireAnalyst } from "@/lib/session";
import type { CasePage } from "@/lib/types";

export const metadata: Metadata = { title: "Cases" };

const PAGE_SIZE = 25;

type QueueResult = { ok: true; page: CasePage; now: number } | { ok: false; error: ApiError };

async function loadQueue(filters: QueueFilters): Promise<QueueResult> {
  try {
    const page = await listCases({ ...filters, limit: PAGE_SIZE });
    // Ages are measured against the moment the page was fetched (request time, never prerendered).
    return { ok: true, page, now: Date.now() };
  } catch (err) {
    if (err instanceof ApiError) return { ok: false, error: err };
    throw err;
  }
}

function pageLabel(count: number, later: boolean, more: boolean): string {
  const cases = `${count} ${count === 1 ? "case" : "cases"}`;
  if (!later && !more) return cases;
  if (!later) return `First ${cases}`;
  return more ? `${cases} on this page` : `${cases}, end of the queue`;
}

async function Queue({ searchParams }: { searchParams: PageProps<"/cases">["searchParams"] }) {
  const [analyst, sp] = await Promise.all([requireAnalyst(), searchParams]);
  if (!analyst.role) return <NoAccess email={analyst.email} />;

  const filters = parseFilters(sp);
  const result = await loadQueue(filters);
  const filterBar = <QueueFilterBar filters={filters} />;

  if (!result.ok) {
    const { error } = result;
    if (error.status === 403) return <NoAccess email={analyst.email} />;
    return (
      <div className="space-y-4">
        {filterBar}
        {error.status === 503 ? (
          <ApiUnreachable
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
  const filtered = Boolean(filters.status || filters.priority);

  if (items.length === 0) {
    return (
      <div className="space-y-4">
        {filterBar}
        <StateMessage
          icon={<Inbox />}
          title={filtered ? "No cases match these filters" : filters.cursor ? "No more cases" : "The queue is empty"}
          role="status"
          action={
            filtered || filters.cursor ? (
              <Link href="/cases" className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
                Show all cases
              </Link>
            ) : undefined
          }
        >
          {filtered
            ? "Try another status or priority."
            : "Cases open here when the engine declines a payment or sends it to review."}
        </StateMessage>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {filterBar}
      <div className="overflow-hidden rounded-lg border bg-surface">
        <CaseQueue items={items} me={analyst.userId} now={now} />
        <nav
          aria-label="Pagination"
          className="flex min-h-12 items-center gap-3 border-t bg-muted/30 px-4 py-2"
        >
          <p className="text-xs text-muted-foreground tabular" aria-live="polite">
            {pageLabel(items.length, Boolean(filters.cursor), Boolean(next_cursor))}
          </p>
          <div className="ml-auto flex gap-2">
            {filters.cursor ? (
              <Link
                href={queueHref({ status: filters.status, priority: filters.priority })}
                className={cn(buttonVariants({ variant: "ghost", className: "pressable h-10 sm:h-8" }))}
              >
                First page
              </Link>
            ) : null}
            {next_cursor ? (
              <Link
                href={queueHref({ ...filters, cursor: next_cursor })}
                className={cn(buttonVariants({ variant: "outline", className: "pressable h-10 sm:h-8" }))}
              >
                Next page
              </Link>
            ) : null}
          </div>
        </nav>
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
