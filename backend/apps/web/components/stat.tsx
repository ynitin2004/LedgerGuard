import type { ReactNode } from "react";
import { ArrowDownRight, ArrowRight, ArrowUpRight } from "lucide-react";

import { cn } from "@/lib/utils";

export interface Change {
  /** "+12.4%", "+0.8 pts", "no change". */
  text: string;
  direction: "up" | "down" | "flat";
  /** "vs previous 24 hours". */
  against: string;
}

const ARROW = { up: ArrowUpRight, down: ArrowDownRight, flat: ArrowRight } as const;

/**
 * The console's one stat tile: label, figure, then either a change against the previous
 * period or a plain detail line. Changes are drawn in neutral ink on purpose: a higher
 * decline rate is not "good" or "bad" by itself, and the decision colours mean only what the
 * engine decided.
 */
export function StatTile({
  label,
  value,
  detail,
  change,
  tone,
  className,
}: {
  label: ReactNode;
  value: string;
  detail?: ReactNode;
  change?: Change;
  tone?: "decline" | "review";
  className?: string;
}) {
  const Arrow = change ? ARROW[change.direction] : null;
  return (
    <div className={cn("min-w-0 px-4 py-4 sm:px-5", className)}>
      <dt className="flex items-center gap-2 text-sm text-muted-foreground">
        {tone ? (
          <span aria-hidden className={cn("h-3 w-1 rounded-full", tone === "decline" ? "bg-decline" : "bg-review")} />
        ) : null}
        {label}
      </dt>
      <dd className="mt-1.5 font-mono text-figure font-medium tracking-tight tabular">{value}</dd>
      {change && Arrow ? (
        <dd className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-0.5 font-mono font-medium text-foreground tabular">
            <Arrow aria-hidden className="size-3.5" />
            {change.text}
          </span>
          {change.against}
        </dd>
      ) : null}
      {detail ? <dd className="mt-0.5 text-xs text-muted-foreground">{detail}</dd> : null}
    </div>
  );
}
