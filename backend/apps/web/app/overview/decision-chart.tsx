"use client";

import { useId, useState, type KeyboardEvent, type PointerEvent } from "react";

import { DECISION_LABEL, formatCount, formatDayUtc, formatHourUtc, formatTick } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { Decision } from "@/lib/types";

export interface HourBucket {
  /** Start of the hour, epoch ms (UTC). */
  t: number;
  approve: number;
  review: number;
  decline: number;
}

/** Baseline first: declines sit on the axis so their trend reads without subtraction. */
const STACK: Decision[] = ["decline", "review", "approve"];
const LEGEND: Decision[] = ["approve", "review", "decline"];
const FILL: Record<Decision, string> = {
  approve: "bg-chart-approve",
  review: "bg-chart-review",
  decline: "bg-chart-decline",
};

const HOUR = 3_600_000;

function niceMax(max: number): number {
  if (max <= 0) return 4;
  const half = max / 2;
  const mag = 10 ** Math.floor(Math.log10(half));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= half) ?? 10 * mag;
  return Math.max(2, Math.ceil(step) * 2);
}

function total(b: HourBucket): number {
  return b.approve + b.review + b.decline;
}

function rangeLabel(t: number): string {
  return `${formatDayUtc(t)}, ${formatHourUtc(t)}–${formatHourUtc(t + HOUR)} UTC`;
}

function showTick(t: number, i: number, n: number, windowHours: number): string | null {
  const h = new Date(t).getUTCHours();
  if (windowHours <= 1) return formatHourUtc(t);
  if (windowHours <= 24) return h === 0 ? formatDayUtc(t) : h % 6 === 0 ? formatHourUtc(t) : null;
  return h === 0 && i < n - 6 ? formatDayUtc(t) : null;
}

/**
 * Decisions per hour, stacked (decline, review, approve). Pointer or arrow keys move a
 * crosshair over the hours; the readout lists every decision for that hour. The same numbers
 * are in the table under the chart, so nothing depends on hovering.
 */
export function DecisionChart({ buckets, windowHours }: { buckets: HourBucket[]; windowHours: number }) {
  const [active, setActive] = useState<number | null>(null);
  const readoutId = useId();
  const n = buckets.length;
  const max = niceMax(Math.max(0, ...buckets.map(total)));
  const sums = LEGEND.map((d) => [d, buckets.reduce((s, b) => s + b[d], 0)] as const);
  const empty = sums.every(([, v]) => v === 0);
  const dense = n > 48;

  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    const rect = e.currentTarget.getBoundingClientRect();
    const i = Math.floor(((e.clientX - rect.left) / rect.width) * n);
    setActive(Math.min(n - 1, Math.max(0, i)));
  }

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    const step = e.shiftKey ? 6 : 1;
    if (e.key === "ArrowRight") setActive((a) => Math.min(n - 1, (a ?? -1) + step));
    else if (e.key === "ArrowLeft") setActive((a) => Math.max(0, (a ?? n) - step));
    else if (e.key === "Home") setActive(0);
    else if (e.key === "End") setActive(n - 1);
    else if (e.key === "Escape") setActive(null);
    else return;
    e.preventDefault();
  }

  const current = active === null ? null : buckets[active];

  return (
    <div className="space-y-4">
      <ul className="flex flex-wrap gap-x-5 gap-y-1.5 text-sm" aria-label="Legend">
        {sums.map(([d, v]) => (
          <li key={d} className="flex items-center gap-2">
            <span aria-hidden className={cn("size-2.5 rounded-[2px]", FILL[d])} />
            <span className="text-muted-foreground">{DECISION_LABEL[d]}</span>
            <span className="font-mono font-medium tabular">{formatCount(v)}</span>
          </li>
        ))}
      </ul>

      <div className="grid grid-cols-[auto_1fr] gap-x-2">
        {/* Y axis: 0, half, max. Ticks in full under 10,000. */}
        <div aria-hidden className="relative h-48 w-9 font-mono text-2xs text-muted-foreground tabular sm:h-60">
          {[1, 0.5, 0].map((f) => (
            <span key={f} className="absolute right-0 -translate-y-1/2" style={{ top: `${(1 - f) * 100}%` }}>
              {formatTick(max * f)}
            </span>
          ))}
        </div>

        <div
          role="group"
          tabIndex={0}
          aria-roledescription="chart"
          aria-label={`Decisions per hour, last ${windowHours === 168 ? "7 days" : `${windowHours} ${windowHours === 1 ? "hour" : "hours"}`}. Arrow keys move between hours.`}
          aria-describedby={readoutId}
          onPointerMove={onPointerMove}
          onPointerLeave={() => setActive(null)}
          onKeyDown={onKeyDown}
          onBlur={() => setActive(null)}
          className="relative h-48 touch-pan-y rounded-sm outline-offset-4 sm:h-60"
        >
          {/* Gridlines: hairline, solid, recessive. */}
          {[1, 0.5].map((f) => (
            <div
              key={f}
              aria-hidden
              className="absolute inset-x-0 h-px bg-grid"
              style={{ top: `${(1 - f) * 100}%` }}
            />
          ))}
          <div aria-hidden className="absolute inset-x-0 bottom-0 h-px bg-rule-strong" />

          <div aria-hidden className={cn("absolute inset-0 flex items-end", dense ? "gap-px" : "gap-0.5")}>
            {buckets.map((b, i) => {
              const sum = total(b);
              return (
                <div
                  key={b.t}
                  className={cn(
                    "relative flex h-full min-w-0 flex-1 items-end justify-center",
                    active === i && "bg-foreground/[0.06]",
                  )}
                >
                  {sum > 0 ? (
                    <div
                      className="flex w-full max-w-6 flex-col-reverse gap-0.5"
                      style={{ height: `${(sum / max) * 100}%` }}
                    >
                      {STACK.map((d, si) => {
                        if (b[d] === 0) return null;
                        const topMost = STACK.slice(si + 1).every((x) => b[x] === 0);
                        return (
                          <div
                            key={d}
                            className={cn(
                              "min-h-px w-full",
                              FILL[d],
                              topMost && (dense ? "rounded-t-[1px]" : "rounded-t-[3px]"),
                            )}
                            style={{ flexGrow: b[d], flexBasis: 0 }}
                          />
                        );
                      })}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>

          {empty ? (
            <p className="absolute inset-0 grid place-items-center text-sm text-muted-foreground">
              No payments in this window.
            </p>
          ) : null}

          {current && active !== null ? (
            <div
              aria-hidden
              className={cn(
                "pointer-events-none absolute top-2 z-10 w-52 rounded-md border bg-surface-raised px-3 py-2.5 text-xs shadow-lg shadow-black/40",
                active / n > 0.55 ? "-translate-x-[calc(100%+12px)]" : "translate-x-3",
              )}
              style={{ left: `${((active + 0.5) / n) * 100}%` }}
            >
              <p className="mb-2 text-muted-foreground">{rangeLabel(current.t)}</p>
              <ul className="space-y-1">
                {LEGEND.map((d) => (
                  <li key={d} className="flex items-center gap-2">
                    <span className={cn("h-0.5 w-3 rounded-full", FILL[d])} />
                    <span className="font-mono text-sm font-medium tabular">{formatCount(current[d])}</span>
                    <span className="text-muted-foreground">{DECISION_LABEL[d]}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 border-t pt-1.5 text-muted-foreground">
                <span className="font-mono text-foreground tabular">{formatCount(total(current))}</span> payments
              </p>
            </div>
          ) : null}
        </div>

        {/* X axis */}
        <div />
        <div aria-hidden className="relative mt-1.5 h-4 font-mono text-2xs text-muted-foreground tabular">
          {buckets.map((b, i) => {
            const label = showTick(b.t, i, n, windowHours);
            if (!label) return null;
            return (
              <span
                key={b.t}
                className="absolute -translate-x-1/2 whitespace-nowrap"
                style={{ left: `${((i + 0.5) / n) * 100}%` }}
              >
                {label}
              </span>
            );
          })}
        </div>
      </div>

      <p id={readoutId} className="sr-only" aria-live="polite">
        {current
          ? `${rangeLabel(current.t)}: ${current.approve} approved, ${current.review} review, ${current.decline} declined.`
          : ""}
      </p>

      <details className="group text-sm">
        <summary className="inline-flex cursor-pointer items-center gap-1.5 rounded-sm text-muted-foreground select-none hover:text-foreground">
          <span className="transition-transform duration-150 group-open:rotate-90" aria-hidden>
            ›
          </span>
          Show as table
        </summary>
        <div className="mt-3 max-h-72 overflow-auto rounded-md border">
          <table className="w-full text-sm">
            <caption className="sr-only">Decisions per hour (UTC)</caption>
            <thead className="sticky top-0 bg-surface-raised text-xs text-muted-foreground">
              <tr>
                <th scope="col" className="px-3 py-2 text-left font-medium">Hour (UTC)</th>
                {LEGEND.map((d) => (
                  <th key={d} scope="col" className="px-3 py-2 text-right font-medium">
                    {DECISION_LABEL[d]}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="font-mono tabular">
              {buckets.filter((b) => total(b) > 0).map((b) => (
                <tr key={b.t} className="border-t">
                  <td className="px-3 py-1.5 font-sans whitespace-nowrap">
                    {formatDayUtc(b.t)}, {formatHourUtc(b.t)}
                  </td>
                  {LEGEND.map((d) => (
                    <td key={d} className="px-3 py-1.5 text-right">
                      {formatCount(b[d])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </div>
  );
}
