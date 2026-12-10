"use client";

import { useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceDot, XAxis, YAxis } from "recharts";
import { Tabs as TabsPrimitive } from "radix-ui";

import { segmentTrack, segmentTrigger } from "@/components/segmented";
import { ChartContainer, ChartTooltip, type ChartConfig } from "@/components/ui/chart";
import { formatCount, formatDayUtc } from "@/lib/format";
import { weekCoverage } from "@/lib/metrics";
import { cn } from "@/lib/utils";
import type { MetricRun, MetricWeek } from "@/lib/types";

export const METRICS = [
  { key: "precision_decline", label: "Precision at decline", short: "Precision, decline" },
  { key: "recall_decline", label: "Recall at decline", short: "Recall, decline" },
  { key: "precision_flag", label: "Precision at flag", short: "Precision, flag" },
  { key: "recall_flag", label: "Recall at flag", short: "Recall, flag" },
  { key: "pr_auc", label: "PR-AUC", short: "PR-AUC" },
] as const;
type MetricKey = (typeof METRICS)[number]["key"];

interface Row {
  week: string;
  t: number;
  active: number | null;
  shadow: number | null;
  activeWeek?: MetricWeek;
  shadowWeek?: MetricWeek;
  /** The week ends after cutoff - maturity_days: its numbers cover only part of it. */
  partial: boolean;
  /** Plotted series: complete weeks solid; the partial tail dashed, joined to the last complete week. */
  activeDone: number | null;
  activeTail: number | null;
  shadowDone: number | null;
  shadowTail: number | null;
}

const pct = (v: number | null) => (v === null ? "—" : `${(v * 100).toFixed(1)}%`);
const day = (iso: string) => formatDayUtc(Date.parse(`${iso}T00:00:00Z`));

function rows(run: MetricRun, key: MetricKey): Row[] {
  const active = run.models.find((m) => m.role === "active");
  const shadow = run.models.find((m) => m.role === "shadow");
  const weeks = new Set([...(active?.weeks ?? []), ...(shadow?.weeks ?? [])].map((w) => w.week_start));
  const { isPartial } = weekCoverage(run);
  const out: Row[] = [...weeks].sort().map((week) => {
    const a = active?.weeks.find((w) => w.week_start === week);
    const s = shadow?.weeks.find((w) => w.week_start === week);
    const partial = isPartial(week);
    const av = a?.[key] ?? null;
    const sv = s?.[key] ?? null;
    return {
      week,
      t: Date.parse(week),
      active: av,
      shadow: sv,
      activeWeek: a,
      shadowWeek: s,
      partial,
      activeDone: partial ? null : av,
      activeTail: partial ? av : null,
      shadowDone: partial ? null : sv,
      shadowTail: partial ? sv : null,
    };
  });
  // Join the dashed tail to the last complete week so the line doesn't break.
  const first = out.findIndex((r) => r.partial);
  if (first > 0) {
    out[first - 1].activeTail = out[first - 1].activeDone;
    out[first - 1].shadowTail = out[first - 1].shadowDone;
  }
  return out;
}

function Readout({
  row,
  label,
  activeVersion,
  shadowVersion,
  upTo,
}: {
  row: Row;
  label: string;
  activeVersion?: string;
  shadowVersion?: string;
  upTo: string;
}) {
  const w = row.activeWeek;
  return (
    <div className="w-56 rounded-md border bg-surface-raised px-3 py-2.5 text-xs shadow-lg shadow-black/40">
      <p className="mb-2 text-muted-foreground">
        Week of {day(row.week)}
        {row.partial ? <span className="text-review">, partial: payments up to {upTo}</span> : null}
      </p>
      <ul className="space-y-1">
        <li className="flex items-center gap-2">
          <span aria-hidden className="h-0.5 w-3 rounded-full bg-primary" />
          <span className="font-mono text-sm font-medium tabular">{pct(row.active)}</span>
          <span className="text-muted-foreground">{activeVersion} (active)</span>
        </li>
        {shadowVersion ? (
          <li className="flex items-center gap-2">
            <span aria-hidden className="h-0 w-3 border-t border-dashed border-chart-neutral" />
            <span className="font-mono text-sm font-medium tabular">{pct(row.shadow)}</span>
            <span className="text-muted-foreground">{shadowVersion} (shadow)</span>
          </li>
        ) : null}
      </ul>
      {w ? (
        <p className="mt-2 border-t pt-1.5 text-muted-foreground">
          {label}. {formatCount(w.payments)} payments, {formatCount(w.frauds)} labelled frauds, {formatCount(w.flagged)} flagged,{" "}
          {formatCount(w.declined)} declined
          {w.degraded ? <span className="text-decline">. Degraded</span> : null}
        </p>
      ) : null}
    </div>
  );
}

/**
 * Weekly precision, recall or PR-AUC of the active and shadow model, from labels as they
 * arrived (M13). Weeks the fixed rule marked degraded carry a marker on the active line.
 * Undefined weeks (no fraud labelled, nothing flagged) are gaps, never zeros. The same
 * numbers are in the table under the chart. A week that ends after cutoff - maturity_days
 * holds only part of its payments: it is drawn dashed with a hollow point and said so.
 */
export function WeeklyChart({ run }: { run: MetricRun }) {
  const [key, setKey] = useState<MetricKey>("precision_decline");
  const metric = METRICS.find((m) => m.key === key)!;
  const data = rows(run, key);
  const active = run.models.find((m) => m.role === "active");
  const shadow = run.models.find((m) => m.role === "shadow");
  const degraded = data.filter((r) => r.activeWeek?.degraded);
  const partial = data.filter((r) => r.partial);
  const { maturedUntil } = weekCoverage(run);
  const upTo = formatDayUtc(maturedUntil - 1);
  const config = {
    active: { label: `${active?.model_version ?? "active"} (active)`, color: "var(--primary)" },
    shadow: { label: `${shadow?.model_version ?? "shadow"} (shadow)`, color: "var(--chart-neutral)" },
  } satisfies ChartConfig;

  return (
    <div className="space-y-4">
      <TabsPrimitive.Root value={key} onValueChange={(v) => setKey(v as MetricKey)}>
        <TabsPrimitive.List aria-label="Metric" className={cn(segmentTrack, "w-fit max-w-full")}>
          {METRICS.map((m) => (
            <TabsPrimitive.Trigger key={m.key} value={m.key} className={segmentTrigger}>
              {m.short}
            </TabsPrimitive.Trigger>
          ))}
        </TabsPrimitive.List>
      </TabsPrimitive.Root>

      <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-sm" aria-label="Legend">
        <li className="flex items-center gap-2">
          <span aria-hidden className="h-0.5 w-4 rounded-full bg-primary" />
          <span className="font-mono text-code">{active?.model_version}</span>
          <span className="text-muted-foreground">active</span>
        </li>
        {shadow ? (
          <li className="flex items-center gap-2">
            <span aria-hidden className="w-4 border-t-2 border-dashed border-chart-neutral" />
            <span className="font-mono text-code">{shadow.model_version}</span>
            <span className="text-muted-foreground">shadow</span>
          </li>
        ) : null}
        <li className="flex items-center gap-2">
          <span aria-hidden className="size-2.5 rounded-full border-2 border-chart-decline bg-background" />
          <span className="text-muted-foreground">
            Degraded week ({degraded.length} of {data.length})
          </span>
        </li>
        {partial.length > 0 ? (
          <li className="flex items-center gap-2">
            <span aria-hidden className="size-2.5 rounded-full border-2 border-primary bg-background" />
            <span className="text-muted-foreground">Partial week, payments up to {upTo}</span>
          </li>
        ) : null}
      </ul>

      <ChartContainer
        config={config}
        className="aspect-auto h-64 w-full sm:h-72"
        role="img"
        aria-label={`${metric.label} per week for the active${shadow ? " and shadow" : ""} model, ${data.length} weeks, ${degraded.length} degraded${partial.length ? `, the last ${partial.length === 1 ? "week" : `${partial.length} weeks`} partial (payments up to ${upTo})` : ""}. The table below lists every value.`}
      >
        <LineChart data={data} margin={{ top: 12, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--grid)" />
          <XAxis
            dataKey="week"
            tickFormatter={day}
            tickLine={false}
            axisLine={{ stroke: "var(--rule-strong)" }}
            tickMargin={8}
            minTickGap={24}
            fontFamily="var(--font-mono)"
            fontSize={11}
          />
          <YAxis
            domain={[0, 1]}
            ticks={[0, 0.25, 0.5, 0.75, 1]}
            tickFormatter={(v: number) => `${Math.round(v * 100)}%`}
            tickLine={false}
            axisLine={false}
            width={40}
            fontFamily="var(--font-mono)"
            fontSize={11}
          />
          <ChartTooltip
            cursor={{ stroke: "var(--rule-strong)" }}
            content={({ active: on, payload }) => {
              const row = on && payload?.[0] ? (payload[0].payload as Row) : null;
              return row ? (
                <Readout
                  row={row}
                  label={metric.label}
                  activeVersion={active?.model_version}
                  shadowVersion={shadow?.model_version}
                  upTo={upTo}
                />
              ) : null;
            }}
          />
          {shadow ? (
            <Line
              dataKey="shadowDone"
              type="monotone"
              stroke="var(--color-shadow)"
              strokeWidth={1.5}
              strokeDasharray="4 4"
              dot={false}
              activeDot={false}
              connectNulls={false}
              isAnimationActive={false}
            />
          ) : null}
          {shadow && partial.length > 0 ? (
            <Line
              dataKey="shadowTail"
              type="monotone"
              stroke="var(--color-shadow)"
              strokeOpacity={0.6}
              strokeWidth={1.5}
              strokeDasharray="1 4"
              dot={false}
              activeDot={false}
              connectNulls={false}
              isAnimationActive={false}
            />
          ) : null}
          <Line
            dataKey="activeDone"
            type="monotone"
            stroke="var(--color-active)"
            strokeWidth={2}
            dot={{ r: 2.5, fill: "var(--color-active)", strokeWidth: 0 }}
            activeDot={{ r: 4 }}
            connectNulls={false}
            isAnimationActive={false}
          />
          {partial.length > 0 ? (
            <Line
              dataKey="activeTail"
              type="monotone"
              stroke="var(--color-active)"
              strokeWidth={2}
              strokeDasharray="5 4"
              // Hollow point: the week is not over yet in the data.
              dot={(props: { cx?: number; cy?: number; index?: number; payload?: Row }) =>
                props.payload?.partial && props.cx !== undefined && props.cy !== undefined ? (
                  <circle
                    key={`tail-${props.index}`}
                    cx={props.cx}
                    cy={props.cy}
                    r={4}
                    fill="var(--background)"
                    stroke="var(--color-active)"
                    strokeWidth={2}
                  />
                ) : (
                  <g key={`tail-${props.index}`} />
                )
              }
              activeDot={false}
              connectNulls={false}
              isAnimationActive={false}
            />
          ) : null}
          {degraded.filter((r) => r.active !== null).map((r) => (
            <ReferenceDot
              key={r.week}
              x={r.week}
              y={r.active!}
              r={5}
              fill="var(--background)"
              stroke="var(--chart-decline)"
              strokeWidth={2}
              ifOverflow="extendDomain"
            />
          ))}
        </LineChart>
      </ChartContainer>

      <details className="group text-sm">
        <summary className="inline-flex cursor-pointer items-center gap-1.5 rounded-sm text-muted-foreground select-none hover:text-foreground">
          <span className="transition-transform duration-150 group-open:rotate-90" aria-hidden>
            ›
          </span>
          Show as table
        </summary>
        <div className="mt-3 max-h-80 overflow-auto rounded-md border">
          <table className="w-full min-w-[36rem] text-sm">
            <caption className="sr-only">Weekly metrics of the active and shadow model</caption>
            <thead className="sticky top-0 bg-surface-raised text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 text-left font-medium">Week of</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Payments</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">Frauds</th>
                <th scope="col" className="px-3 py-2 text-right font-medium">{metric.short}, {active?.model_version}</th>
                {shadow ? <th scope="col" className="px-3 py-2 text-right font-medium">{shadow.model_version}</th> : null}
                <th scope="col" className="px-3 py-2 text-left font-medium">Degraded</th>
              </tr>
            </thead>
            <tbody className="font-mono tabular">
              {data.map((r) => (
                <tr key={r.week} className="border-t">
                  <td className="px-3 py-1.5 font-sans whitespace-nowrap">
                    {day(r.week)}
                    {r.partial ? <span className="block text-xs text-review">Partial: payments up to {upTo}</span> : null}
                  </td>
                  <td className="px-3 py-1.5 text-right">{r.activeWeek ? formatCount(r.activeWeek.payments) : "—"}</td>
                  <td className="px-3 py-1.5 text-right">{r.activeWeek ? formatCount(r.activeWeek.frauds) : "—"}</td>
                  <td className="px-3 py-1.5 text-right">{pct(r.active)}</td>
                  {shadow ? <td className="px-3 py-1.5 text-right">{pct(r.shadow)}</td> : null}
                  <td className={cn("px-3 py-1.5 font-sans", r.activeWeek?.degraded ? "text-decline" : "text-muted-foreground")}>
                    {r.activeWeek?.degraded ? "Yes" : "No"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
