import { Suspense } from "react";
import Link from "next/link";
import { Building2, Globe2 } from "lucide-react";

import { Brand } from "@/components/brand";
import { STATUS_DOT } from "@/components/case-badges";
import { MainNav, NavLinks } from "@/components/sidebar-nav";
import { UserMenu } from "@/components/user-menu";
import { ApiError, getCaseCounts } from "@/lib/api";
import { formatCount, shortId, STATUS_LABEL } from "@/lib/format";
import { getAnalyst } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { CaseStatus } from "@/lib/types";

/** Workflow order, the way a case moves; each count opens the queue filtered to it. */
const COUNT_ORDER: { status: CaseStatus; href: string }[] = [
  { status: "open", href: "/cases?status=open" },
  { status: "summarizing", href: "/cases?status=summarizing" },
  { status: "summarized", href: "/cases?status=summarized" },
  { status: "needs_review", href: "/cases?status=needs_review" },
  { status: "escalated", href: "/cases?tab=escalated" },
  { status: "closed", href: "/cases?tab=closed" },
];

const SECTION_LABEL = "px-2.5 pb-1.5 text-xs font-medium text-muted-foreground";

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
    <ul>
      {COUNT_ORDER.map(({ status, href }) => {
        const n = counts[status] ?? 0;
        return (
          <li key={status}>
            <Link
              href={href}
              className="flex h-8 items-center gap-2.5 rounded-md px-2.5 text-sm transition-colors duration-150 hover:bg-surface-raised"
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

/** Cases still being worked (every status except closed): the badge on "Case queue". */
async function QueueCount() {
  const analyst = await getAnalyst();
  if (!analyst?.role) return null;
  let counts: Partial<Record<CaseStatus, number>>;
  try {
    counts = await getCaseCounts();
  } catch (err) {
    if (!(err instanceof ApiError)) throw err;
    return null;
  }
  const n = Object.entries(counts).reduce((sum, [s, c]) => (s === "closed" ? sum : sum + (c ?? 0)), 0);
  return (
    <span className="ml-auto rounded-sm bg-accent px-1.5 py-px font-mono text-xs text-accent-foreground tabular">
      {formatCount(n)}
      <span className="sr-only"> not closed</span>
    </span>
  );
}

function CountsSkeleton() {
  return (
    <div aria-hidden>
      {COUNT_ORDER.map(({ status }) => (
        <div key={status} className="flex h-8 items-center gap-2.5 px-2.5">
          <span className="size-1.5 rounded-full bg-muted" />
          <span className="h-3 flex-1 rounded-sm bg-muted" />
        </div>
      ))}
    </div>
  );
}

/** Whose data the console shows: the analyst's tenant, or every tenant for an admin. */
async function Workspace() {
  const analyst = await getAnalyst();
  if (!analyst) return null;
  const all = analyst.role === "admin";
  const tenant = analyst.tenantId;
  return (
    <div
      className="flex h-11 items-center gap-2.5 rounded-md border bg-background/60 px-2.5"
      title={all ? "Admins see every tenant's cases" : tenant ? `Tenant ${tenant}` : "No tenant on this account"}
    >
      <span
        aria-hidden
        className="grid size-6 shrink-0 place-items-center rounded-sm bg-accent text-accent-foreground [&_svg]:size-3.5"
      >
        {all ? <Globe2 /> : <Building2 />}
      </span>
      <span className="flex min-w-0 flex-col leading-tight">
        <span className="truncate text-sm font-medium">{all ? "All tenants" : "Tenant"}</span>
        {!all ? (
          <span translate="no" className="truncate font-mono text-xs text-muted-foreground">
            {tenant ? shortId(tenant) : "none"}
          </span>
        ) : (
          <span className="truncate text-xs text-muted-foreground">Admin view</span>
        )}
      </span>
    </div>
  );
}

async function Account() {
  const analyst = await getAnalyst();
  if (!analyst) return null;
  return <UserMenu email={analyst.email} role={analyst.role} tenantId={analyst.tenantId} />;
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
 * Session-bound parts (workspace, counts) stream in their own Suspense boundaries, so the
 * navigation is part of the static shell.
 */
export function SidebarBody({ withBrand = false }: { withBrand?: boolean }) {
  return (
    <div className="flex h-full min-h-0 flex-col">
      {withBrand ? (
        <div className="flex h-14 shrink-0 items-center border-b px-4">
          <BrandLink />
        </div>
      ) : null}
      <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-3 pt-4 pb-6">
        <section aria-label="Workspace">
          <h2 className={SECTION_LABEL}>Workspace</h2>
          <Suspense fallback={<div aria-hidden className="h-11 rounded-md border bg-muted/40" />}>
            <Workspace />
          </Suspense>
        </section>
        <div>
          <h2 className={SECTION_LABEL}>Console</h2>
          <Suspense fallback={<NavLinks />}>
            <MainNav
              queueCount={
                <Suspense fallback={null}>
                  <QueueCount />
                </Suspense>
              }
            />
          </Suspense>
        </div>
        <section aria-label="Cases by status">
          <h2 className={SECTION_LABEL}>Case status</h2>
          <Suspense fallback={<CountsSkeleton />}>
            <CaseCounts />
          </Suspense>
        </section>
      </div>
    </div>
  );
}

/** The top bar's account button. */
export function BarAccount() {
  return (
    <Suspense fallback={<div aria-hidden className="size-9 rounded-md bg-muted/50" />}>
      <Account />
    </Suspense>
  );
}
