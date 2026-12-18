import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { BarChart3 } from "lucide-react";

import { DecisionChart, type HourBucket } from "@/app/overview/decision-chart";
import { DemoSection } from "@/app/overview/demo-section";
import { AnalystActions, CaseBacklog, KpiStrip, LlmBudget, TopReasons } from "@/app/overview/panels";
import { SystemHealth, SystemHealthSkeleton } from "@/app/overview/system-health";
import { WindowSwitch, parseWindow } from "@/app/overview/window-switch";
import { Panel, PanelHeader } from "@/components/panel";
import { ApiUnreachable, GenericError, NoAccess } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, getOverview } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { requireAnalyst } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { Overview } from "@/lib/types";

export const metadata: Metadata = { title: "Overview" };

const HOUR = 3_600_000;

/** One bucket per hour across the whole window; hours the API omits (no payments) are zero. */
function hourBuckets(overview: Overview): HourBucket[] {
  const since = Date.parse(overview.since);
  const start = Math.floor(since / HOUR) * HOUR;
  const end = Math.floor((since + overview.window_hours * HOUR) / HOUR) * HOUR;
  const byHour = new Map(overview.hourly.map((h) => [Date.parse(h.hour), h]));
  const out: HourBucket[] = [];
  for (let t = start; t <= end; t += HOUR) {
    const h = byHour.get(t);
    out.push({ t, approve: h?.approve ?? 0, review: h?.review ?? 0, decline: h?.decline ?? 0 });
  }
  return out;
}

async function OverviewBody({ searchParams }: { searchParams: PageProps<"/overview">["searchParams"] }) {
  const [analyst, sp] = await Promise.all([requireAnalyst(), searchParams]);
  if (!analyst.role) return <NoAccess email={analyst.email} />;
  const win = parseWindow(sp.window);

  let overview: Overview;
  try {
    overview = await getOverview(win.hours);
  } catch (err) {
    if (!(err instanceof ApiError)) throw err;
    if (err.status === 403) return <NoAccess email={analyst.email} />;
    const retry = (
      <Link href={`/overview?window=${win.key}`} className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
        Try again
      </Link>
    );
    return err.status === 503 ? (
      <ApiUnreachable what="the overview" action={retry} />
    ) : (
      <GenericError message={`The overview couldn't be loaded: ${err.message}`} action={retry} />
    );
  }

  const windowLabel = win.label;
  const admin = Boolean(overview.llm);

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-sm text-muted-foreground">
          {overview.scope === "all_tenants" ? "All tenants" : "Your tenant"}, since{" "}
          <time dateTime={overview.since} className="text-foreground">
            {formatDateTime(overview.since)}
          </time>
        </p>
        <WindowSwitch current={win.key} />
      </div>

      <KpiStrip overview={overview} windowLabel={windowLabel} />

      <div className="grid gap-4 lg:grid-cols-3 lg:items-start [&>*]:min-w-0">
        <Panel aria-labelledby="hourly-title" className="lg:col-span-2">
          <PanelHeader
            id="hourly-title"
            icon={<BarChart3 />}
            title="Decisions per hour"
            aside="Engine decisions, UTC hours"
          />
          <div className="px-4 py-4 sm:px-5">
            <DecisionChart buckets={hourBuckets(overview)} windowHours={overview.window_hours} />
          </div>
        </Panel>
        <TopReasons overview={overview} windowLabel={windowLabel} />
      </div>

      <div className={cn("grid gap-4 md:grid-cols-2 [&>*]:min-w-0", admin && "xl:grid-cols-3")}>
        <CaseBacklog overview={overview} />
        <AnalystActions overview={overview} windowLabel={windowLabel} />
        {overview.llm ? <LlmBudget llm={overview.llm} /> : null}
      </div>
    </div>
  );
}

function OverviewSkeleton() {
  return (
    <div className="space-y-4" aria-busy aria-label="Loading the overview">
      <div className="flex justify-between">
        <Skeleton className="h-5 w-56" />
        <Skeleton className="h-9 w-44" />
      </div>
      <Skeleton className="h-[7.5rem] rounded-lg" />
      <div className="grid gap-4 lg:grid-cols-3">
        <Skeleton className="h-[25rem] rounded-lg lg:col-span-2" />
        <Skeleton className="h-[25rem] rounded-lg" />
      </div>
    </div>
  );
}

export default function OverviewPage({ searchParams }: PageProps<"/overview">) {
  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold tracking-tight">Overview</h1>
        <p className="text-sm text-muted-foreground">
          What the engine decided, what is waiting for an analyst, and how the system is running.
        </p>
      </div>
      {/* Renders nothing for users without a demo merchant, so no skeleton holds its place. */}
      <Suspense fallback={null}>
        <DemoSection />
      </Suspense>
      <Suspense fallback={<OverviewSkeleton />}>
        <OverviewBody searchParams={searchParams} />
      </Suspense>
      <Suspense fallback={<SystemHealthSkeleton />}>
        <SystemHealth />
      </Suspense>
    </div>
  );
}
