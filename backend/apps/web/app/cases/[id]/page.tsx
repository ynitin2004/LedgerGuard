import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { ChevronLeft } from "lucide-react";

import { ActivityFeed } from "@/app/cases/[id]/activity-feed";
import { AiSummary } from "@/app/cases/[id]/ai-summary";
import { CaseHeader } from "@/app/cases/[id]/case-header";
import { RecentActivity, RiskPanel, TriggeredReasons } from "@/app/cases/[id]/case-summary";
import { Evidence } from "@/app/cases/[id]/evidence";
import { GraphPanel, GraphSkeleton, Related } from "@/app/cases/[id]/related";
import { ApiUnreachable, GenericError, NoAccess } from "@/components/states";
import { UnderlineTabs } from "@/components/underline-tabs";
import { buttonVariants } from "@/components/ui/button";
import { ApiError, getAnalysts, getCase, getRiskConfig } from "@/lib/api";
import { emailMap, personLabel, shortId } from "@/lib/format";
import { requireAnalyst } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { AnalystEntry, CaseDetail } from "@/lib/types";

export const metadata: Metadata = { title: "Case" };

type CaseResult = { ok: true; detail: CaseDetail; now: number } | { ok: false; error: ApiError };

async function loadCase(id: string): Promise<CaseResult> {
  try {
    const detail = await getCase(id);
    // Due times are measured against the moment the case was fetched (request time).
    return { ok: true, detail, now: Date.now() };
  } catch (err) {
    if (err instanceof ApiError) return { ok: false, error: err };
    throw err;
  }
}

async function optional<T>(load: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await load();
  } catch (err) {
    if (err instanceof ApiError) return fallback;
    throw err;
  }
}

function BackLink() {
  return (
    <Link
      href="/cases"
      className="-ml-1.5 inline-flex h-8 items-center gap-1 rounded-md pr-2 pl-1 text-sm text-muted-foreground transition-colors duration-150 hover:bg-muted hover:text-foreground"
    >
      <ChevronLeft aria-hidden className="size-4" />
      Case queue
    </Link>
  );
}

/** Loading data happens inside the segment's Suspense boundary (loading.tsx). */
export default async function CasePage({ params, searchParams }: PageProps<"/cases/[id]">) {
  const [analyst, { id }, sp] = await Promise.all([requireAnalyst(), params, searchParams]);
  if (!analyst.role) return <NoAccess email={analyst.email} />;
  const VIEWS = ["summary", "evidence", "related", "activity"] as const;
  const view = VIEWS.find((v) => v === sp.view) ?? "summary";

  const [result, config, analysts] = await Promise.all([
    loadCase(id),
    optional(getRiskConfig, null),
    optional(getAnalysts, [] as AnalystEntry[]),
  ]);
  if (!result.ok) {
    const { error } = result;
    // 404: missing or another tenant's case (never revealed as 403). 422: not a case id.
    if (error.status === 404 || error.status === 422) notFound();
    if (error.status === 403) return <NoAccess email={analyst.email} />;
    return (
      <div className="space-y-4">
        <BackLink />
        {error.status === 503 ? (
          <ApiUnreachable
            what="this case"
            action={
              <Link href={`/cases/${encodeURIComponent(id)}`} className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
                Try again
              </Link>
            }
          />
        ) : (
          <GenericError message={`This case couldn't be loaded: ${error.message}`} />
        )}
      </div>
    );
  }

  const { detail, now } = result;
  const viewer = { userId: analyst.userId, role: analyst.role };
  const emails = emailMap(analysts);
  // The picker lists analysts of the case's own tenant (admins receive every tenant's).
  const assignees = analysts
    .filter((a) => a.tenant_id === detail.tenant_id && a.user_id !== analyst.userId)
    .map((a) => ({ userId: a.user_id, label: a.email ?? shortId(a.user_id) }))
    .toSorted((a, b) => a.label.localeCompare(b.label));
  const assignedLabel = detail.assigned_to ? personLabel(detail.assigned_to, analyst.userId, emails) : null;
  const base = `/cases/${detail.id}`;

  const rules = Object.fromEntries((config?.rules.rules ?? []).map((r) => [r.code, r.description]));
  const count = detail.actions.length;

  return (
    <div className="space-y-4">
      <BackLink />
      <CaseHeader
        detail={detail}
        viewer={viewer}
        now={now}
        assignedLabel={assignedLabel}
        assignees={assignees}
      />

      <UnderlineTabs
        label="Case views"
        current={view}
        tabs={[
          { key: "summary", href: base, label: "Summary" },
          { key: "evidence", href: `${base}?view=evidence`, label: "Evidence" },
          { key: "related", href: `${base}?view=related`, label: "Related" },
          {
            key: "activity",
            href: `${base}?view=activity`,
            label: "Activity",
            badge: count ? (
              <span className="rounded-sm bg-muted px-1.5 font-mono text-2xs leading-5 text-muted-foreground tabular">
                {count}
              </span>
            ) : undefined,
          },
        ]}
      />

      {view === "summary" ? (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_20rem] lg:items-start xl:grid-cols-[minmax(0,1fr)_24rem]">
          <div className="min-w-0 space-y-4">
            <AiSummary detail={detail} rules={rules} />
            <TriggeredReasons detail={detail} rules={rules} />
          </div>
          <div className="min-w-0 space-y-4">
            <RiskPanel detail={detail} thresholds={config?.thresholds ?? null} policy={config?.policy_version ?? null} />
            <RecentActivity detail={detail} me={analyst.userId} emails={emails} />
          </div>
        </div>
      ) : view === "evidence" ? (
        <Evidence items={detail.evidence} />
      ) : view === "related" ? (
        <Related
          detail={detail}
          me={analyst.userId}
          emails={emails}
          graph={
            <Suspense fallback={<GraphSkeleton />}>
              <GraphPanel caseId={detail.id} />
            </Suspense>
          }
        />
      ) : (
        <div className="max-w-3xl">
          <ActivityFeed detail={detail} me={analyst.userId} emails={emails} />
        </div>
      )}
    </div>
  );
}
