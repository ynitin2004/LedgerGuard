import Link from "next/link";
import { X } from "lucide-react";

import { UnderlineTabs } from "@/components/underline-tabs";
import type { CaseQuery } from "@/lib/api";
import { STATUS_LABEL } from "@/lib/format";
import { CASE_STATUSES, type CaseStatus } from "@/lib/types";

/**
 * Queue tabs. Each maps to one API filter: the engine-or-analyst decision for Declined,
 * Review and Approved after review (`current_decision`, ADR-052), the workflow status for
 * Escalated and Closed.
 */
export const QUEUE_TABS = [
  { key: "all", label: "All", query: {} },
  { key: "declined", label: "Declined", query: { currentDecision: "decline" } },
  { key: "review", label: "Review", query: { currentDecision: "review" } },
  { key: "escalated", label: "Escalated", query: { status: "escalated" } },
  { key: "closed", label: "Closed", query: { status: "closed" } },
  { key: "approved", label: "Approved after review", query: { currentDecision: "approve" } },
] as const satisfies readonly { key: string; label: string; query: CaseQuery }[];

export type QueueTab = (typeof QUEUE_TABS)[number]["key"];

export interface QueueFilters {
  tab: QueueTab;
  /** A single status, from the sidebar's counts (only with the All tab). */
  status?: CaseStatus;
  cursor?: string;
  /** The case shown in the analysis panel (xl and up). */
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
  const selected = first(sp.case);
  return {
    tab,
    status:
      tab === "all" && (CASE_STATUSES as readonly string[]).includes(status ?? "") ? (status as CaseStatus) : undefined,
    cursor: first(sp.cursor) || undefined,
    selected: selected && UUID.test(selected) ? selected : undefined,
  };
}

export function apiQuery(f: QueueFilters): CaseQuery {
  const tab = QUEUE_TABS.find((t) => t.key === f.tab)!;
  return { ...tab.query, ...(f.status ? { status: f.status } : {}), cursor: f.cursor };
}

/** Queue URL. Changing the tab or status returns to the first page (callers drop the cursor). */
export function queueHref(f: Partial<QueueFilters>): string {
  const params = new URLSearchParams();
  if (f.tab && f.tab !== "all") params.set("tab", f.tab);
  if (f.status) params.set("status", f.status);
  if (f.cursor) params.set("cursor", f.cursor);
  if (f.selected) params.set("case", f.selected);
  const qs = params.toString();
  return qs ? `/cases?${qs}` : "/cases";
}

/** Underlined tabs over the queue; they scroll sideways on phones. */
export function QueueTabs({ filters }: { filters: QueueFilters }) {
  return (
    <div className="space-y-3">
      <UnderlineTabs
        label="Queue"
        current={filters.status ? null : filters.tab}
        tabs={QUEUE_TABS.map((t) => ({ key: t.key, href: queueHref({ tab: t.key }), label: t.label }))}
      />
      {filters.status ? (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          Showing status
          <Link
            href="/cases"
            scroll={false}
            className="pressable inline-flex h-7 items-center gap-1.5 rounded-full border border-rule-strong pr-1.5 pl-2.5 text-xs font-medium text-foreground transition-colors duration-150 hover:bg-muted"
            aria-label={`Remove the status filter ${STATUS_LABEL[filters.status]}`}
          >
            {STATUS_LABEL[filters.status]}
            <X aria-hidden className="size-3.5 text-muted-foreground" />
          </Link>
        </p>
      ) : null}
    </div>
  );
}
