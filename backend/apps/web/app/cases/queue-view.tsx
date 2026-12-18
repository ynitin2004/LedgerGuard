"use client";

import { useDeferredValue, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowUpRight, CalendarDays, Check, ChevronDown, ChevronRight, Flag, ListFilter, Search, X } from "lucide-react";

import { queueHref, statusFilterable, type QueueFilters } from "@/app/cases/queue-filters";
import { DecisionBadge, PriorityMark, StatusPill } from "@/components/case-badges";
import { CopyId } from "@/components/copy-id";
import { DueBadge } from "@/components/due-badge";
import { ScoreMeter } from "@/components/score-meter";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { formatAgo, formatAmountCode, formatDateTime, mccLabel, mccName, shortId, STATUS_LABEL } from "@/lib/format";
import type { Thresholds } from "@/lib/score";
import { cn } from "@/lib/utils";
import { CASE_STATUSES, type CaseListItem } from "@/lib/types";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const DATE_WINDOWS = [
  { key: "any", label: "Any date", ms: null },
  { key: "1h", label: "Opened in the last hour", ms: 3_600_000 },
  { key: "24h", label: "Opened in the last 24 h", ms: 86_400_000 },
  { key: "7d", label: "Opened in the last 7 days", ms: 7 * 86_400_000 },
] as const;
type DateWindow = (typeof DATE_WINDOWS)[number]["key"];

export interface QueueContext {
  me: string;
  now: number;
  thresholds: Thresholds | null;
  /** user_id -> email, from the analyst directory. */
  emails: Record<string, string>;
  filters: QueueFilters;
  selected?: string;
}

function owner(id: string | null, ctx: QueueContext): { text: string; you: boolean } | null {
  if (!id) return null;
  if (id === ctx.me) return { text: "You", you: true };
  return { text: ctx.emails[id] ?? shortId(id), you: false };
}

function matches(item: CaseListItem, q: string, ctx: QueueContext): boolean {
  const hay = [
    item.id,
    item.transaction_id,
    item.customer_token,
    item.payment?.merchant,
    item.payment?.mcc,
    mccName(item.payment?.mcc),
    item.assigned_to ? (ctx.emails[item.assigned_to] ?? "") : "unassigned",
  ];
  return hay.some((h) => typeof h === "string" && h.toLowerCase().includes(q));
}

/* -------------------------------------------------------------------------------------------- */
/* Filter row                                                                                   */
/* -------------------------------------------------------------------------------------------- */

const TRIGGER =
  "pressable inline-flex h-9 shrink-0 items-center gap-2 rounded-md border bg-surface px-3 text-sm whitespace-nowrap transition-colors duration-150 hover:bg-muted aria-expanded:bg-muted";

function MenuLink({ href, active, children }: { href: string; active: boolean; children: ReactNode }) {
  return (
    <DropdownMenuItem asChild>
      <Link href={href} scroll={false} aria-current={active ? "true" : undefined}>
        <span className="min-w-0 flex-1">{children}</span>
        {active ? <Check aria-hidden className="size-4 text-primary" /> : null}
      </Link>
    </DropdownMenuItem>
  );
}

function FilterRow({
  ctx,
  query,
  setQuery,
  date,
  setDate,
  shown,
  total,
  searchRef,
}: {
  ctx: QueueContext;
  query: string;
  setQuery: (q: string) => void;
  date: DateWindow;
  setDate: (d: DateWindow) => void;
  shown: number;
  total: number;
  searchRef: React.RefObject<HTMLInputElement | null>;
}) {
  const f = ctx.filters;
  const base = { tab: f.tab, status: f.status, priority: f.priority };
  const canStatus = statusFilterable(f.tab);
  const narrowed = query.trim() !== "" || date !== "any";

  return (
    <div className="flex flex-wrap items-center gap-2" role="search" aria-label="Filter the queue">
      <label className="relative flex h-9 min-w-0 flex-1 basis-56 items-center sm:max-w-80">
        <span className="sr-only">Search this page</span>
        <Search aria-hidden className="pointer-events-none absolute left-2.5 size-4 text-muted-foreground" />
        <input
          ref={searchRef}
          type="search"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          name="q"
          placeholder="Search case, merchant, customer…"
          autoComplete="off"
          spellCheck={false}
          className="h-9 w-full min-w-0 rounded-md border bg-surface pr-9 pl-8 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40 [&::-webkit-search-cancel-button]:hidden"
        />
        {query ? (
          <button
            type="button"
            onClick={() => setQuery("")}
            aria-label="Clear search"
            className="absolute right-1 grid size-7 place-items-center rounded-sm text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X aria-hidden className="size-3.5" />
          </button>
        ) : (
          <kbd
            aria-hidden
            className="pointer-events-none absolute right-2 hidden h-5 items-center rounded-sm border px-1.5 font-mono text-2xs text-muted-foreground sm:inline-flex"
          >
            /
          </kbd>
        )}
      </label>

      <DropdownMenu>
        <DropdownMenuTrigger className={cn(TRIGGER, f.status && "border-primary/50 text-accent-foreground")} disabled={!canStatus}>
          <ListFilter aria-hidden className="size-4 text-muted-foreground" />
          {f.status ? STATUS_LABEL[f.status] : "Any status"}
          <ChevronDown aria-hidden className="size-3.5 text-muted-foreground" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-56">
          <MenuLink href={queueHref({ ...base, status: undefined })} active={!f.status}>
            Any status
          </MenuLink>
          <DropdownMenuSeparator />
          {CASE_STATUSES.map((s) => (
            <MenuLink key={s} href={queueHref({ ...base, status: s })} active={f.status === s}>
              {STATUS_LABEL[s]}
            </MenuLink>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>

      <DropdownMenu>
        <DropdownMenuTrigger className={cn(TRIGGER, f.priority && "border-primary/50 text-accent-foreground")}>
          <Flag aria-hidden className="size-4 text-muted-foreground" />
          {f.priority ? `P${f.priority}` : "Any priority"}
          <ChevronDown aria-hidden className="size-3.5 text-muted-foreground" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-64">
          <MenuLink href={queueHref({ ...base, priority: undefined })} active={!f.priority}>
            Any priority
          </MenuLink>
          <DropdownMenuSeparator />
          <MenuLink href={queueHref({ ...base, priority: 1 })} active={f.priority === 1}>
            P1 <span className="text-muted-foreground">· engine declined, 4 h</span>
          </MenuLink>
          <MenuLink href={queueHref({ ...base, priority: 2 })} active={f.priority === 2}>
            P2 <span className="text-muted-foreground">· sent to review, 24 h</span>
          </MenuLink>
        </DropdownMenuContent>
      </DropdownMenu>

      <DropdownMenu>
        <DropdownMenuTrigger className={cn(TRIGGER, date !== "any" && "border-primary/50 text-accent-foreground")}>
          <CalendarDays aria-hidden className="size-4 text-muted-foreground" />
          {date === "any" ? "Any date" : `Last ${date}`}
          <ChevronDown aria-hidden className="size-3.5 text-muted-foreground" />
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-64">
          <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">Filters the cases on this page</DropdownMenuLabel>
          {DATE_WINDOWS.map((w) => (
            <DropdownMenuItem key={w.key} onSelect={() => setDate(w.key)}>
              <span className="min-w-0 flex-1">{w.label}</span>
              {date === w.key ? <Check aria-hidden className="size-4 text-primary" /> : null}
            </DropdownMenuItem>
          ))}
        </DropdownMenuContent>
      </DropdownMenu>

      <p className="ml-auto text-sm text-muted-foreground tabular" aria-live="polite">
        {narrowed ? `${shown} of ${total} on this page` : null}
      </p>
    </div>
  );
}

/* -------------------------------------------------------------------------------------------- */
/* Rows                                                                                         */
/* -------------------------------------------------------------------------------------------- */

function MerchantCell({ item }: { item: CaseListItem }) {
  const p = item.payment;
  const category = mccLabel(p?.mcc);
  return (
    <div className="min-w-0">
      <p className="truncate" title={[p?.merchant, category].filter(Boolean).join(" · ") || undefined}>
        {p?.merchant ? (
          <span translate="no" className="font-mono text-code">
            {p.merchant}
          </span>
        ) : (
          <span className="text-muted-foreground">No merchant</span>
        )}
        {p?.mcc ? <span className="text-muted-foreground"> · {mccName(p.mcc)}</span> : null}
      </p>
      <p translate="no" className="truncate font-mono text-xs text-muted-foreground" title={item.customer_token ?? undefined}>
        {item.customer_token ?? "no customer token"}
      </p>
    </div>
  );
}

function DueOwner({ item, ctx }: { item: CaseListItem; ctx: QueueContext }) {
  const o = owner(item.assigned_to, ctx);
  return (
    <div className="min-w-0">
      <p className="flex items-center gap-1.5 whitespace-nowrap">
        <PriorityMark priority={item.priority} />
        <DueBadge dueAt={item.due_at} status={item.status} now={ctx.now} compact />
      </p>
      <p className={cn("truncate text-xs", o ? "text-foreground/90" : "text-muted-foreground")} title={item.assigned_to ?? undefined}>
        {o ? <span className={cn(o.you && "font-medium text-accent-foreground")}>{o.text}</span> : "Unassigned"}
      </p>
    </div>
  );
}

const TH = "h-10 px-3 text-left text-xs font-medium whitespace-nowrap text-muted-foreground first:pl-4 last:pr-3";
const TD = "px-3 py-2.5 align-middle first:pl-4 last:pr-3";

function QueueTable({ items, ctx, rowRefs }: { items: CaseListItem[]; ctx: QueueContext; rowRefs: React.RefObject<(HTMLAnchorElement | null)[]> }) {
  return (
    <table className="hidden w-full table-fixed text-sm md:table">
      <caption className="sr-only">Investigation cases, most urgent first (P1, then newest)</caption>
      <thead className="border-b bg-muted/30">
        <tr>
          <th scope="col" className={cn(TH, "w-[7.25rem]")}>Case</th>
          <th scope="col" className={TH}>Merchant · customer</th>
          <th scope="col" className={cn(TH, "w-[7.5rem] text-right")}>Amount</th>
          <th scope="col" className={cn(TH, "w-[4.75rem]")}>Risk</th>
          <th scope="col" className={cn(TH, "w-[7.75rem] min-[1800px]:w-[8.5rem]")}>
            <span className="min-[1800px]:hidden">Decision · status</span>
            <span className="hidden min-[1800px]:inline">Engine decision</span>
          </th>
          <th scope="col" className={cn(TH, "hidden w-[8.5rem] min-[1800px]:table-cell")}>Case status</th>
          <th scope="col" className={cn(TH, "w-[10rem]")}>Due · owner</th>
          <th scope="col" className={cn(TH, "w-10")}>
            <span className="sr-only">Open</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {items.map((item, i) => {
          const selected = ctx.selected === item.id;
          const overriddenFrom = item.current_decision !== item.decision ? item.decision : undefined;
          return (
            <tr
              key={item.id}
              className={cn(
                "group relative border-b transition-colors duration-150 last:border-0 hover:bg-muted/50 focus-within:bg-muted/50",
                selected && "xl:bg-accent/45 xl:shadow-[inset_2px_0_0_var(--primary)] xl:hover:bg-accent/55",
              )}
            >
              <td className={TD}>
                <div className="flex items-center gap-0.5">
                  {/* xl and up the row selects the case into the preview; below xl it opens the case. */}
                  <Link
                    ref={(el) => {
                      rowRefs.current[i] = el;
                    }}
                    href={queueHref({ ...ctx.filters, selected: item.id })}
                    scroll={false}
                    aria-current={selected ? "true" : undefined}
                    data-open={`/cases/${item.id}`}
                    className="row-link hidden font-mono text-code font-medium text-primary xl:inline"
                    title={`Case ${item.id}`}
                  >
                    {shortId(item.id)}
                    <span className="sr-only">: preview</span>
                  </Link>
                  <Link
                    href={`/cases/${item.id}`}
                    className="row-link font-mono text-code font-medium text-primary xl:hidden"
                    title={`Case ${item.id}`}
                  >
                    {shortId(item.id)}
                    <span className="sr-only">: open case</span>
                  </Link>
                  <span className="relative z-10">
                    <CopyId value={item.id} label="case" iconOnly />
                  </span>
                </div>
                <p className="text-xs text-muted-foreground" title={formatDateTime(item.created_at)}>
                  {formatAgo(item.created_at, ctx.now)}
                </p>
              </td>
              <td className={cn(TD, "min-w-0")}>
                <MerchantCell item={item} />
              </td>
              <td className={cn(TD, "text-right font-mono text-code whitespace-nowrap tabular")}>
                {item.payment ? formatAmountCode(item.payment.amount_minor, item.payment.currency) : <span className="text-muted-foreground">—</span>}
              </td>
              <td className={TD}>
                <ScoreMeter score={item.score} thresholds={ctx.thresholds} />
              </td>
              <td className={TD}>
                <div className="flex flex-col items-start gap-1">
                  <DecisionBadge decision={item.current_decision} overriddenFrom={overriddenFrom} />
                  <StatusPill status={item.status} className="min-[1800px]:hidden" />
                </div>
              </td>
              <td className={cn(TD, "hidden min-[1800px]:table-cell")}>
                <StatusPill status={item.status} />
              </td>
              <td className={cn(TD, "min-w-0")}>
                <DueOwner item={item} ctx={ctx} />
              </td>
              <td className={cn(TD, "text-right")}>
                <Link
                  href={`/cases/${item.id}`}
                  className="relative z-10 hidden size-8 place-items-center rounded-md text-muted-foreground opacity-60 transition-[opacity,color,background-color] duration-150 group-hover:opacity-100 hover:bg-surface-raised hover:text-foreground focus-visible:opacity-100 xl:inline-grid"
                  title="Open the case page"
                >
                  <ArrowUpRight aria-hidden className="size-4" />
                  <span className="sr-only">Open case {shortId(item.id)}</span>
                </Link>
                <ChevronRight
                  aria-hidden
                  className="ml-auto size-4 text-rule-strong transition-colors duration-150 group-hover:text-foreground xl:hidden"
                />
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

/** Phones: one card per case; the whole card opens the case page. */
function QueueCards({ items, ctx }: { items: CaseListItem[]; ctx: QueueContext }) {
  return (
    <ul className="divide-y md:hidden" aria-label="Investigation cases">
      {items.map((item) => {
        const o = owner(item.assigned_to, ctx);
        const overriddenFrom = item.current_decision !== item.decision ? item.decision : undefined;
        return (
          <li key={item.id} className="relative px-4 py-3 transition-colors duration-150 active:bg-muted/60">
            <div className="flex items-baseline gap-2">
              <Link href={`/cases/${item.id}`} className="row-link font-mono text-code font-medium text-primary" title={`Case ${item.id}`}>
                {shortId(item.id)}
                <span className="sr-only">: open case</span>
              </Link>
              <span className="text-xs text-muted-foreground">{formatAgo(item.created_at, ctx.now)}</span>
              <span className="ml-auto font-mono text-code font-medium whitespace-nowrap tabular">
                {item.payment ? formatAmountCode(item.payment.amount_minor, item.payment.currency) : "—"}
              </span>
            </div>
            <p className="mt-0.5 truncate text-sm">
              <span translate="no" className="font-mono text-code">{item.payment?.merchant ?? "—"}</span>
              {item.payment?.mcc ? <span className="text-muted-foreground"> · {mccName(item.payment.mcc)}</span> : null}
            </p>
            <div className="mt-2 flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
              <DecisionBadge decision={item.current_decision} overriddenFrom={overriddenFrom} />
              <StatusPill status={item.status} />
              <span className="font-mono text-code tabular text-muted-foreground" title="Risk score">
                {item.score === null ? "—" : item.score.toFixed(3)}
              </span>
            </div>
            <div className="mt-2 flex items-center gap-2 text-xs">
              <PriorityMark priority={item.priority} />
              <DueBadge dueAt={item.due_at} status={item.status} now={ctx.now} compact className="text-xs" />
              <span className={cn("ml-auto min-w-0 truncate", o ? "text-foreground/90" : "text-muted-foreground")}>
                {o?.text ?? "Unassigned"}
              </span>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

/* -------------------------------------------------------------------------------------------- */
/* The view                                                                                     */
/* -------------------------------------------------------------------------------------------- */

const XL = "(min-width: 80rem)";

/**
 * The queue's interactive part: the filter row (search and date filter the cases on this page;
 * status and priority go to the API), the table from md, cards on phones, and keyboard
 * navigation: `/` focuses search, `j`/`k` move between cases (selecting into the preview from xl),
 * `o` opens the focused case.
 */
export function QueueView({ items, ctx, footer }: { items: CaseListItem[]; ctx: QueueContext; footer: ReactNode }) {
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [date, setDate] = useState<DateWindow>("any");
  const deferred = useDeferredValue(query.trim().toLowerCase());
  const searchRef = useRef<HTMLInputElement>(null);
  const rowRefs = useRef<(HTMLAnchorElement | null)[]>([]);

  const visible = useMemo(() => {
    const win = DATE_WINDOWS.find((w) => w.key === date)?.ms ?? null;
    return items.filter((item) => {
      if (win !== null && ctx.now - Date.parse(item.created_at) > win) return false;
      return deferred ? matches(item, deferred, ctx) : true;
    });
  }, [items, deferred, date, ctx]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      const t = e.target as HTMLElement;
      if (t.closest("input, textarea, select, [contenteditable=true], [role=menu], [role=dialog]")) return;
      if (e.key === "/") {
        e.preventDefault();
        searchRef.current?.focus();
        return;
      }
      if (!window.matchMedia(XL).matches) return;
      const links = rowRefs.current.filter((l): l is HTMLAnchorElement => Boolean(l && l.isConnected));
      if (!links.length) return;
      const at = links.findIndex((l) => l === document.activeElement || l.getAttribute("aria-current") === "true");
      if (e.key === "j" || e.key === "k") {
        e.preventDefault();
        const next = links[Math.min(links.length - 1, Math.max(0, at + (e.key === "j" ? 1 : -1)))];
        next.focus();
        next.click();
      } else if (e.key === "o" && at >= 0) {
        e.preventDefault();
        router.push(links[at].dataset.open!);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [router]);

  const exactId = UUID.test(query.trim()) ? query.trim().toLowerCase() : null;

  return (
    <div className="space-y-3">
      <FilterRow
        ctx={ctx}
        query={query}
        setQuery={setQuery}
        date={date}
        setDate={setDate}
        shown={visible.length}
        total={items.length}
        searchRef={searchRef}
      />
      <div className="min-w-0 overflow-hidden rounded-lg border bg-surface">
        {visible.length ? (
          <>
            <QueueTable items={visible} ctx={ctx} rowRefs={rowRefs} />
            <QueueCards items={visible} ctx={ctx} />
          </>
        ) : (
          <div role="status" className="space-y-2 px-4 py-8 text-center">
            <p className="font-medium">No case on this page matches</p>
            <p className="text-sm text-muted-foreground">
              Search and the date filter only look at the cases loaded here.
              {exactId ? (
                <>
                  {" "}
                  <Link href={`/cases/${exactId}`} className="text-primary underline-offset-4 hover:underline">
                    Open case {shortId(exactId)} directly
                  </Link>
                </>
              ) : null}
            </p>
            <button
              type="button"
              onClick={() => {
                setQuery("");
                setDate("any");
              }}
              className="pressable mt-2 inline-flex h-9 items-center rounded-md border px-3 text-sm hover:bg-muted"
            >
              Clear search and date
            </button>
          </div>
        )}
        {footer}
      </div>
    </div>
  );
}
