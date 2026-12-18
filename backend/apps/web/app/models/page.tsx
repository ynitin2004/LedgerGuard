import { Suspense } from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { LineChart } from "lucide-react";

import { ChallengerPanel, HeldOutTable, ModelTiles, RegistryTable, callout } from "@/app/models/parts";
import { WeeklyChart } from "@/app/models/weekly-chart";
import { Panel, PanelHeader } from "@/components/panel";
import { SegmentedLinks } from "@/components/segmented";
import { ApiUnreachable, GenericError, NoAccess } from "@/components/states";
import { buttonVariants } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, getModels } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { requireAnalyst } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { ModelsOverview } from "@/lib/types";

export const metadata: Metadata = { title: "Models" };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function MetricsEmpty() {
  return (
    <div role="status" className="space-y-2 px-4 py-6 sm:px-5">
      <p className="font-medium">No weekly metrics for your API clients yet</p>
      <p className="max-w-prose text-sm text-muted-foreground">
        Weekly precision and recall are computed from outcomes the merchant reports (chargebacks, confirmed fraud, refunds)
        once payments are old enough to have them. None have been computed for a client in your tenant, so there is no
        trend to draw. The training-time results above still apply.
      </p>
    </div>
  );
}

async function ModelsBody({ searchParams }: { searchParams: PageProps<"/models">["searchParams"] }) {
  const [analyst, sp] = await Promise.all([requireAnalyst(), searchParams]);
  if (!analyst.role) return <NoAccess email={analyst.email} />;
  const requested = typeof sp.client === "string" && UUID.test(sp.client) ? sp.client : undefined;

  let data: ModelsOverview;
  try {
    data = await getModels(requested);
  } catch (err) {
    if (!(err instanceof ApiError)) throw err;
    if (err.status === 403) return <NoAccess email={analyst.email} />;
    const retry = (
      <Link href="/models" className={cn(buttonVariants({ variant: "outline" }), "h-9")}>
        {err.status === 404 ? "Show the default client" : "Try again"}
      </Link>
    );
    if (err.status === 503) return <ApiUnreachable what="the model registry" action={retry} />;
    return (
      <GenericError
        message={err.status === 404 ? "That API client isn't in your tenant." : `The models couldn't be loaded: ${err.message}`}
        action={retry}
      />
    );
  }

  const active = data.models.find((m) => m.role === "active");
  const shadow = data.models.find((m) => m.role === "shadow");
  const run = data.runs[0];
  const client = data.metrics_clients.find((c) => c.client_id === data.client_id);

  return (
    <div className="space-y-4">
      {active ? (
        <ModelTiles model={active} />
      ) : (
        <Panel className="px-4 py-5 text-sm text-muted-foreground sm:px-5">No model is active. An admin activates one.</Panel>
      )}

      <div className={cn("grid gap-4 [&>*]:min-w-0", run && "xl:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]")}>
        <Panel aria-labelledby="weekly-title">
          <PanelHeader
            id="weekly-title"
            icon={<LineChart />}
            title="Since deployment, by week"
            aside={
              run
                ? `From reported outcomes${client ? `, client ${client.name}` : ""}${run.computed_at ? `. Run of ${formatDateTime(run.computed_at)}` : ""}`
                : "From reported outcomes"
            }
          />
          {data.metrics_clients.length > 1 ? (
            <div className="border-b px-4 py-3 sm:px-5">
              <SegmentedLinks
                label="API client"
                current={data.client_id ?? ""}
                segments={data.metrics_clients.map((c) => ({
                  key: c.client_id,
                  href: `/models?client=${c.client_id}`,
                  label: c.name,
                }))}
              />
            </div>
          ) : null}
          {run ? (
            <div className="px-4 py-4 sm:px-5">
              <WeeklyChart run={run} />
            </div>
          ) : (
            <MetricsEmpty />
          )}
        </Panel>

        {run ? (
          <Panel aria-labelledby="callout-title" className="self-start">
            <PanelHeader id="callout-title" title="What the numbers say" aside="Written by a fixed template, not AI" />
            <div className="m-4 space-y-3 border-l-2 border-primary/60 pl-4 text-base text-pretty sm:m-5">
              {callout(run).map((line) => (
                <p key={line}>{line}</p>
              ))}
            </div>
          </Panel>
        ) : null}
      </div>

      <div className="grid gap-4 xl:grid-cols-2 xl:items-start [&>*]:min-w-0">
        <ChallengerPanel challenger={shadow} />
        {active ? <HeldOutTable model={active} /> : null}
      </div>

      <RegistryTable models={data.models} />
    </div>
  );
}

function ModelsSkeleton() {
  return (
    <div className="space-y-4" aria-busy aria-label="Loading the models">
      <Skeleton className="h-[9.5rem] rounded-lg" />
      <div className="grid gap-4 xl:grid-cols-[2fr_1fr]">
        <Skeleton className="h-[26rem] rounded-lg" />
        <Skeleton className="h-[26rem] rounded-lg" />
      </div>
    </div>
  );
}

export default function ModelsPage({ searchParams }: PageProps<"/models">) {
  return (
    <div className="space-y-5">
      <div className="space-y-1">
        <h1 className="text-xl font-semibold tracking-tight">Models</h1>
        <p className="text-sm text-muted-foreground">
          Which model decides, how it scored on held-out data when it was trained, and how it has done since on outcomes
          merchants reported.
        </p>
      </div>
      <Suspense fallback={<ModelsSkeleton />}>
        <ModelsBody searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
