import { Suspense } from "react";
import Link from "next/link";

import { Brand } from "@/components/brand";
import { STATUS_DOT } from "@/components/case-badges";
import { MainNav, NavLinks } from "@/components/sidebar-nav";
import { UserMenu } from "@/components/user-menu";
import { ApiError, getCaseCounts } from "@/lib/api";
import { formatCount, STATUS_LABEL } from "@/lib/format";
import { getAnalyst } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { CaseStatus } from "@/lib/types";

/** Most urgent first; the queue tab or status filter each count opens. */
const COUNT_ORDER: { status: CaseStatus; href: string }[] = [
  { status: "escalated", href: "/cases?tab=escalated" },
  { status: "needs_review", href: "/cases?status=needs_review" },
  { status: "summarized", href: "/cases?status=summarized" },
  { status: "summarizing", href: "/cases?status=summarizing" },
  { status: "open", href: "/cases?status=open" },
  { status: "closed", href: "/cases?tab=closed" },
];

async function CaseCounts() {
  const analyst = await getAnalyst();
  if (!analyst?.role) return null;
  let counts: Partial<Record<CaseStatus, number>>;
  try {
    counts = await getCaseCounts();
  } catch (err) {
    if (!(err instanceof ApiError)) throw err;
    return <p className="px-2.5 text-xs text-muted-foreground">Counts unavailable: the API didn&apos;t answer.</p>;
  }
  return (
    <ul className="space-y-0.5">
      {COUNT_ORDER.map(({ status, href }) => {
        const n = counts[status] ?? 0;
        return (
          <li key={status}>
            <Link
              href={href}
              className="flex h-8 items-center gap-2.5 rounded-md px-2.5 text-sm transition-colors duration-150 hover:bg-surface-raised/60"
            >
              <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", STATUS_DOT[status])} />
              <span className={cn("min-w-0 flex-1 truncate", n === 0 ? "text-muted-foreground" : "text-foreground")}>
                {STATUS_LABEL[status]}
              </span>
              <span
                className={cn(
                  "font-mono text-xs tabular",
                  status === "escalated" && n > 0
                    ? "rounded-sm bg-decline-soft px-1.5 py-px text-decline"
                    : "text-muted-foreground",
                )}
              >
                {formatCount(n)}
              </span>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function CountsSkeleton() {
  return (
    <div aria-hidden className="space-y-0.5">
      {COUNT_ORDER.map(({ status }) => (
        <div key={status} className="flex h-8 items-center gap-2.5 px-2.5">
          <span className="size-1.5 rounded-full bg-muted" />
          <span className="h-3 flex-1 rounded-sm bg-muted" />
        </div>
      ))}
    </div>
  );
}

async function Account({ placement }: { placement: "sidebar" | "bar" }) {
  const analyst = await getAnalyst();
  if (!analyst) return null;
  return <UserMenu email={analyst.email} role={analyst.role} tenantId={analyst.tenantId} placement={placement} />;
}

export function BrandLink() {
  return (
    <Link href="/overview" className="rounded-sm text-base" aria-label="LedgerGuard, overview">
      <Brand />
    </Link>
  );
}

/**
 * The sidebar's contents, shared by the fixed column (lg and up) and the drawer below lg.
 * Session-bound parts (counts, account) stream in their own Suspense boundaries, so the
 * brand and navigation are part of the static shell.
 */
export function SidebarBody() {
  return (
    <div className="flex h-full min-h-0 flex-col">
      <div className="flex h-14 shrink-0 items-center px-4">
        <BrandLink />
      </div>
      <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-2 pt-2 pb-4">
        <Suspense fallback={<NavLinks />}>
          <MainNav />
        </Suspense>
        <section aria-label="Cases by status" className="space-y-1">
          <h2 className="px-2.5 text-xs text-muted-foreground">
            Cases by status
          </h2>
          <Suspense fallback={<CountsSkeleton />}>
            <CaseCounts />
          </Suspense>
        </section>
      </div>
      <div className="shrink-0 space-y-2 border-t px-2 py-3">
        <p className="mx-2.5 inline-flex h-6 items-center rounded-sm border border-dashed border-rule-strong px-2 text-xs text-muted-foreground">
          Synthetic data
        </p>
        <Suspense fallback={<div aria-hidden className="h-11 rounded-md bg-muted/50" />}>
          <Account placement="sidebar" />
        </Suspense>
      </div>
    </div>
  );
}

/** The phone and tablet top bar's account button (the sidebar's lives in the drawer). */
export function BarAccount() {
  return (
    <Suspense fallback={<div aria-hidden className="size-10 rounded-md bg-muted/50" />}>
      <Account placement="bar" />
    </Suspense>
  );
}
