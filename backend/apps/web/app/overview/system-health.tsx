import type { ReactNode } from "react";
import { Activity, PlugZap } from "lucide-react";

import { Panel, PanelHeader } from "@/components/panel";
import { PercentileStrip } from "@/components/percentile-strip";
import { Skeleton } from "@/components/ui/skeleton";
import { formatCount } from "@/lib/format";
import { getSystemHealth } from "@/lib/prometheus";
import { requireAnalyst } from "@/lib/session";

const ASIDE = "System-wide, all tenants. Live from Prometheus.";

function Cell({ title, detail, children }: { title: string; detail: string; children: ReactNode }) {
  return (
    <div className="min-w-0 space-y-2 px-4 py-4 sm:px-5">
      <h3 className="text-sm text-muted-foreground">{title}</h3>
      {children}
      <p className="text-xs text-muted-foreground">{detail}</p>
    </div>
  );
}

function Figure({ value, unit }: { value: string | null; unit: string }) {
  if (value === null) return <p className="text-sm text-muted-foreground">No recent traffic</p>;
  return (
    <p className="flex items-baseline gap-1.5">
      <span className="font-mono text-xl font-medium tabular">{value}</span>
      <span className="text-sm text-muted-foreground">{unit}</span>
    </p>
  );
}

const GRID = "grid divide-y md:grid-cols-2 md:divide-y-0 xl:grid-cols-[1fr_2fr_1fr_1.4fr] xl:divide-x max-xl:md:[&>div:nth-child(-n+2)]:border-b max-xl:md:[&>div:nth-child(odd)]:border-r";

/** Throughput, hot-path latency, outbox backlog and consumer lag. Streams in on its own. */
export async function SystemHealth() {
  const analyst = await requireAnalyst();
  if (!analyst.role) return null;
  const health = await getSystemHealth();

  if (!health.ok) {
    return (
      <Panel aria-labelledby="health-title">
        <PanelHeader id="health-title" icon={<Activity />} title="System health" aside={ASIDE} />
        <div role="status" className="flex gap-3 px-4 py-5 sm:px-5">
          <PlugZap aria-hidden className="mt-0.5 size-5 shrink-0 text-muted-foreground" />
          <div className="space-y-1">
            <p className="font-medium">Metrics unavailable</p>
            <p className="max-w-prose text-sm text-muted-foreground">
              Prometheus didn&apos;t answer, so throughput, latency and lag can&apos;t be shown. The rest of
              this page comes from the API and is unaffected.
            </p>
          </div>
        </div>
      </Panel>
    );
  }

  const throughput = health.throughput === null ? null : health.throughput.toFixed(2);
  const count = (v: number | null) => (v === null ? null : formatCount(v));
  const anyLatency = Object.values(health.latency).some((v) => v !== null);
  const lagTotal = health.consumers.reduce<number | null>(
    (sum, c) => (c.lag === null ? sum : (sum ?? 0) + c.lag),
    null,
  );

  return (
    <Panel aria-labelledby="health-title">
      <PanelHeader id="health-title" icon={<Activity />} title="System health" aside={ASIDE} />
      <div className={GRID}>
        <Cell title="Throughput" detail="Decisions per second, 1-minute rate">
          <Figure value={throughput} unit="/s" />
        </Cell>
        <Cell title="Hot-path latency" detail="POST /v1/transactions, last 5 minutes (interpolated from histogram buckets)">
          {anyLatency ? (
            <PercentileStrip values={health.latency} target={{ ms: 100, label: "p99 target: under 100 ms" }} />
          ) : (
            <p className="text-sm text-muted-foreground">No recent traffic in the last 5 minutes</p>
          )}
        </Cell>
        <Cell title="Outbox backlog" detail="Events written but not yet published">
          <Figure value={count(health.outboxBacklog)} unit="events" />
        </Cell>
        <Cell title="Consumer lag" detail="Messages behind, per consumer group">
          {health.consumers.length ? (
            <>
              <Figure value={count(lagTotal)} unit="total" />
              <dl className="grid grid-cols-[1fr_auto] gap-x-3 gap-y-0.5 font-mono text-xs">
                {health.consumers.map((c) => (
                  <div key={c.name} className="contents">
                    <dt className="truncate text-muted-foreground">{c.name}</dt>
                    <dd className="text-right tabular">{c.lag === null ? "—" : formatCount(c.lag)}</dd>
                  </div>
                ))}
              </dl>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">No consumers reporting</p>
          )}
        </Cell>
      </div>
    </Panel>
  );
}

export function SystemHealthSkeleton() {
  return (
    <Panel aria-hidden>
      <div className="flex min-h-12 items-center border-b px-4 sm:px-5">
        <Skeleton className="h-4 w-32" />
      </div>
      <div className="grid gap-6 px-4 py-5 sm:px-5 md:grid-cols-2 xl:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <div key={i} className="space-y-2">
            <Skeleton className="h-3.5 w-24" />
            <Skeleton className="h-7 w-32" />
          </div>
        ))}
      </div>
    </Panel>
  );
}
