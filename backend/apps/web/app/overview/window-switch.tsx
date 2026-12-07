import Link from "next/link";

import { cn } from "@/lib/utils";

export const WINDOWS = [
  { key: "1h", hours: 1, label: "1 hour" },
  { key: "24h", hours: 24, label: "24 hours" },
  { key: "7d", hours: 168, label: "7 days" },
] as const;
export type WindowKey = (typeof WINDOWS)[number]["key"];

export function parseWindow(value: string | string[] | undefined): (typeof WINDOWS)[number] {
  const v = Array.isArray(value) ? value[0] : value;
  return WINDOWS.find((w) => w.key === v) ?? WINDOWS[1];
}

/** Time window for everything on the page, kept in the URL (?window=24h) so it can be shared. */
export function WindowSwitch({ current }: { current: WindowKey }) {
  return (
    <nav aria-label="Time window" className="flex items-center gap-3">
      <span className="text-sm text-muted-foreground">Window</span>
      <div className="flex gap-0.5 rounded-md border bg-background p-0.5">
        {WINDOWS.map((w) => {
          const active = w.key === current;
          return (
            <Link
              key={w.key}
              href={w.key === "24h" ? "/overview" : `/overview?window=${w.key}`}
              scroll={false}
              aria-current={active ? "true" : undefined}
              aria-label={`Last ${w.label}`}
              className={cn(
                "pressable inline-flex h-9 items-center rounded-[5px] px-3 font-mono text-sm whitespace-nowrap transition-colors duration-150 sm:h-8",
                active
                  ? "bg-surface-raised font-medium text-foreground ring-1 ring-rule-strong/70"
                  : "text-muted-foreground hover:bg-surface-raised/60 hover:text-foreground",
              )}
            >
              {w.key}
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
