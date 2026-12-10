import type { ReactNode } from "react";
import Link from "next/link";

import { cn } from "@/lib/utils";

/**
 * The console's one segmented control. Links when the choice lives in the URL (time
 * window, model client), and the same look on radix Tabs triggers when it doesn't (Graph /
 * Table): use `segmentTrack` and `segmentItem` there.
 */
export const segmentTrack = "flex min-w-0 gap-0.5 overflow-x-auto rounded-md border bg-background p-0.5 [scrollbar-width:none]";

export function segmentItem(active: boolean): string {
  return cn(
    "pressable inline-flex h-9 shrink-0 items-center rounded-md px-3 text-sm whitespace-nowrap transition-colors duration-150 sm:h-8",
    active
      ? "bg-surface-raised font-medium text-foreground ring-1 ring-rule-strong/70"
      : "text-muted-foreground hover:bg-surface-raised/60 hover:text-foreground",
  );
}

/** The same look on a radix Tabs trigger, where the active state is `data-state=active`. */
export const segmentTrigger = cn(
  segmentItem(false),
  "data-[state=active]:bg-surface-raised data-[state=active]:font-medium data-[state=active]:text-foreground data-[state=active]:ring-1 data-[state=active]:ring-rule-strong/70",
);

export interface Segment {
  key: string;
  href: string;
  label: ReactNode;
  ariaLabel?: string;
}

export function SegmentedLinks({
  label,
  showLabel = true,
  segments,
  current,
  className,
  itemClassName,
}: {
  label: string;
  showLabel?: boolean;
  segments: Segment[];
  current: string;
  className?: string;
  itemClassName?: string;
}) {
  return (
    <nav aria-label={label} className={cn("flex min-w-0 items-center gap-3", className)}>
      {showLabel ? <span className="shrink-0 text-sm text-muted-foreground">{label}</span> : null}
      <div className={segmentTrack}>
        {segments.map((s) => {
          const active = s.key === current;
          return (
            <Link
              key={s.key}
              href={s.href}
              scroll={false}
              aria-current={active ? "true" : undefined}
              aria-label={s.ariaLabel}
              className={cn(segmentItem(active), itemClassName)}
            >
              {s.label}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
