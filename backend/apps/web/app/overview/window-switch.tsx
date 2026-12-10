import { SegmentedLinks } from "@/components/segmented";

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
    <SegmentedLinks
      label="Window"
      current={current}
      itemClassName="font-mono"
      segments={WINDOWS.map((w) => ({
        key: w.key,
        href: w.key === "24h" ? "/overview" : `/overview?window=${w.key}`,
        label: w.key,
        ariaLabel: `Last ${w.label}`,
      }))}
    />
  );
}
