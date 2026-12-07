import type { ReactNode } from "react";
import Link from "next/link";

import { cn } from "@/lib/utils";
import { STATUS_LABEL } from "@/lib/format";
import { CASE_STATUSES, type CaseStatus, type Priority } from "@/lib/types";

export interface QueueFilters {
  status?: CaseStatus;
  priority?: Priority;
  cursor?: string;
}

function first(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

/** Reads filters from the URL; unknown values are ignored rather than sent to the API. */
export function parseFilters(sp: Record<string, string | string[] | undefined>): QueueFilters {
  const status = first(sp.status);
  const priority = first(sp.priority);
  const cursor = first(sp.cursor);
  return {
    status: (CASE_STATUSES as readonly string[]).includes(status ?? "") ? (status as CaseStatus) : undefined,
    priority: priority === "1" ? 1 : priority === "2" ? 2 : undefined,
    cursor: cursor || undefined,
  };
}

/** Filter URL. Changing a filter always returns to the first page (cursor dropped). */
export function queueHref(filters: QueueFilters): string {
  const params = new URLSearchParams();
  if (filters.status) params.set("status", filters.status);
  if (filters.priority) params.set("priority", String(filters.priority));
  if (filters.cursor) params.set("cursor", filters.cursor);
  const qs = params.toString();
  return qs ? `/cases?${qs}` : "/cases";
}

function FilterLink({
  href,
  active,
  children,
}: {
  href: string;
  active: boolean;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      scroll={false}
      aria-current={active ? "true" : undefined}
      className={cn(
        "pressable inline-flex h-9 shrink-0 items-center rounded-md px-2.5 text-sm whitespace-nowrap transition-colors duration-150 sm:h-8",
        active
          ? "bg-foreground font-medium text-surface"
          : "text-muted-foreground hover:bg-muted hover:text-foreground",
      )}
    >
      {children}
    </Link>
  );
}

const PRIORITY_OPTIONS: { value?: Priority; label: string }[] = [
  { label: "All" },
  { value: 1, label: "P1 Declined" },
  { value: 2, label: "P2 Review" },
];

export function QueueFilterBar({ filters }: { filters: QueueFilters }) {
  return (
    <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:gap-6">
      <nav aria-label="Filter by priority" className="flex items-center gap-2">
        <span className="w-16 shrink-0 text-xs text-muted-foreground lg:w-auto">Priority</span>
        <div className="-mx-1 flex gap-0.5 overflow-x-auto px-1">
          {PRIORITY_OPTIONS.map((o) => (
            <FilterLink
              key={o.label}
              href={queueHref({ status: filters.status, priority: o.value })}
              active={filters.priority === o.value}
            >
              {o.label}
            </FilterLink>
          ))}
        </div>
      </nav>
      <nav aria-label="Filter by status" className="flex min-w-0 items-center gap-2">
        <span className="w-16 shrink-0 text-xs text-muted-foreground lg:w-auto">Status</span>
        <div className="-mx-1 flex min-w-0 gap-0.5 overflow-x-auto px-1 [scrollbar-width:thin]">
          <FilterLink href={queueHref({ priority: filters.priority })} active={!filters.status}>
            All
          </FilterLink>
          {CASE_STATUSES.map((s) => (
            <FilterLink
              key={s}
              href={queueHref({ priority: filters.priority, status: s })}
              active={filters.status === s}
            >
              {STATUS_LABEL[s]}
            </FilterLink>
          ))}
        </div>
      </nav>
    </div>
  );
}
