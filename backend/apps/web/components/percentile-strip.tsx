import { formatMs } from "@/lib/format";
import { cn } from "@/lib/utils";

export const PERCENTILE_KEYS = ["p50", "p93", "p97", "p99"] as const;
export type PercentileKey = (typeof PERCENTILE_KEYS)[number];

/**
 * Latency as the project always reports it: p50 / p93 / p97 / p99. Four figures, and under
 * them one scale from 0 to the target (or the p99) with a tick per percentile, so the
 * spread of the tail reads at a glance. A null value prints "no data", never a number.
 */
export function PercentileStrip({
  values,
  target,
  className,
  size = "md",
}: {
  values: Record<PercentileKey, number | null>;
  target?: { ms: number; label: string };
  className?: string;
  size?: "md" | "lg";
}) {
  const known = PERCENTILE_KEYS.map((k) => values[k]).filter((v): v is number => v !== null);
  const top = Math.max(target?.ms ?? 0, ...known, 1);
  const pos = (ms: number) => `${Math.min(100, (ms / top) * 100)}%`;

  return (
    <div className={cn("space-y-3", className)}>
      <dl className="grid grid-cols-4 gap-x-3">
        {PERCENTILE_KEYS.map((k) => {
          const v = values[k];
          return (
            <div key={k} className="min-w-0">
              <dt className="font-mono text-xs text-muted-foreground">{k}</dt>
              <dd
                className={cn(
                  "font-mono font-medium whitespace-nowrap tabular",
                  size === "lg" ? "text-lg sm:text-xl" : "text-sm sm:text-base",
                  v === null && "text-muted-foreground",
                )}
              >
                {v === null ? "no data" : formatMs(v)}
              </dd>
            </div>
          );
        })}
      </dl>
      {known.length > 0 ? (
        <div aria-hidden className="space-y-1">
          <div className="relative h-3">
            <div className="absolute inset-x-0 top-1/2 h-px -translate-y-1/2 bg-rule-strong" />
            {known.length === 4 ? (
              <div
                className="absolute top-1/2 h-1 -translate-y-1/2 rounded-full bg-primary/35"
                style={{ left: pos(values.p50 ?? 0), width: `calc(${pos(values.p99 ?? 0)} - ${pos(values.p50 ?? 0)})` }}
              />
            ) : null}
            {PERCENTILE_KEYS.map((k) => {
              const v = values[k];
              if (v === null) return null;
              return (
                <span
                  key={k}
                  className={cn(
                    "absolute top-0 h-3 w-0.5 -translate-x-1/2 rounded-full",
                    k === "p99" ? "bg-primary" : "bg-foreground/80",
                  )}
                  style={{ left: pos(v) }}
                />
              );
            })}
            {target ? (
              <span
                className="absolute -top-0.5 h-4 w-px -translate-x-1/2 border-l border-dashed border-muted-foreground"
                style={{ left: pos(target.ms) }}
              />
            ) : null}
          </div>
          <div className="flex justify-between font-mono text-2xs text-muted-foreground tabular">
            <span>0</span>
            <span>{formatMs(top)}</span>
          </div>
        </div>
      ) : null}
      {target && known.length > 0 ? (
        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          <span aria-hidden className="h-3 w-px border-l border-dashed border-muted-foreground" />
          {target.label}
        </p>
      ) : null}
    </div>
  );
}
