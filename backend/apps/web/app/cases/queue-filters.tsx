import { UnderlineTabs } from "@/components/underline-tabs";
import type { CaseQuery } from "@/lib/api";
import { formatCount } from "@/lib/format";
import { CASE_STATUSES, type CaseStatus, type Priority } from "@/lib/types";

/**
 * Queue tabs. Each maps to one API filter: the engine-or-analyst decision for Declined,
 * Review and Approved after review (`current_decision`, ADR-052), the workflow status for
 * Escalated and Closed.
 */
export const QUEUE_TABS = [
  { key: "all", label: "All", query: {} },
  { key: "declined", label: "Declined", query: { currentDecision: "decline" } },
  { key: "review", label: "Review", query: { currentDecision: "review" } },
  { key: "approved", label: "Approved after review", query: { currentDecision: "approve" } },
  { key: "escalated", label: "Escalated", query: { status: "escalated" } },
  { key: "closed", label: "Closed", query: { status: "closed" } },
] as const satisfies readonly { key: string; label: string; query: CaseQuery }[];

export type QueueTab = (typeof QUEUE_TABS)[number]["key"];

/** Tabs that filter by decision, so a status filter can narrow them further. */
const STATUS_FILTERABLE: readonly QueueTab[] = ["all", "declined", "review", "approved"];

export function statusFilterable(tab: QueueTab): boolean {
  return STATUS_FILTERABLE.includes(tab);
}

export interface QueueFilters {
  tab: QueueTab;
  /** A single status (the sidebar counts, the status filter); only on decision tabs. */
  status?: CaseStatus;
  priority?: Priority;
  cursor?: string;
  /** The case shown in the preview panel (xl and up). */
  selected?: string;
}

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Reads filters from the URL; unknown values are ignored rather than sent to the API. */
export function parseFilters(sp: Record<string, string | string[] | undefined>): QueueFilters {
  const tab = QUEUE_TABS.find((t) => t.key === first(sp.tab))?.key ?? "all";
  const status = first(sp.status);
  const priority = first(sp.priority);
  const selected = first(sp.case);
  return {
    tab,
    status:
      statusFilterable(tab) && (CASE_STATUSES as readonly string[]).includes(status ?? "")
        ? (status as CaseStatus)
        : undefined,
    priority: priority === "1" ? 1 : priority === "2" ? 2 : undefined,
    cursor: first(sp.cursor) || undefined,
    selected: selected && UUID.test(selected) ? selected : undefined,
  };
}

export function apiQuery(f: QueueFilters): CaseQuery {
  const tab = QUEUE_TABS.find((t) => t.key === f.tab)!;
  return {
    ...tab.query,
    ...(f.status ? { status: f.status } : {}),
    ...(f.priority ? { priority: f.priority } : {}),
    cursor: f.cursor,
  };
}

/** Queue URL. Changing a filter returns to the first page (callers drop the cursor). */
export function queueHref(f: Partial<QueueFilters>): string {
  const params = new URLSearchParams();
  if (f.tab && f.tab !== "all") params.set("tab", f.tab);
  if (f.status) params.set("status", f.status);
  if (f.priority) params.set("priority", String(f.priority));
  if (f.cursor) params.set("cursor", f.cursor);
  if (f.selected) params.set("case", f.selected);
  const qs = params.toString();
  return qs ? `/cases?${qs}` : "/cases";
}

/**
 * Underlined tabs over the queue; they scroll sideways on phones. Counts only on the
 * status tabs (Escalated, Closed): the API counts cases by status, not by decision.
 */
export function QueueTabs({
  filters,
  counts,
}: {
  filters: QueueFilters;
  counts: Partial<Record<CaseStatus, number>> | null;
}) {
  return (
    <UnderlineTabs
      label="Queue"
      current={filters.tab}
      tabs={QUEUE_TABS.map((t) => {
        const status = t.key === "escalated" || t.key === "closed" ? t.key : null;
        const n = status && counts ? (counts[status] ?? 0) : null;
        return {
          key: t.key,
          href: queueHref({ tab: t.key, priority: filters.priority }),
          label: t.label,
          badge:
            n !== null ? (
              <span className="rounded-sm bg-muted px-1.5 font-mono text-2xs leading-5 text-muted-foreground tabular">
                {formatCount(n)}
              </span>
            ) : undefined,
        };
      })}
    />
  );
}
