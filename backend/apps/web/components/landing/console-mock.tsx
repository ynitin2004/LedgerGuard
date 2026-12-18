import type { CSSProperties, ReactNode } from "react";
import { ChevronDown, ChevronLeft, Copy, Gauge, Inbox, ListChecks, BrainCircuit, Search, Sparkles, UserRound } from "lucide-react";

import { cn } from "@/lib/utils";

/**
 * Product imagery for the landing page: the console, drawn in HTML with the console's own
 * tokens and type (IBM Plex), not screenshots. Every case, merchant and customer here is
 * made up for the illustration; the thresholds (0.125 / 0.80), model names, rule codes and
 * their descriptions are the real ones the engine serves.
 *
 * `Screen` draws a fixed-size layout (e.g. 1200 x 740) inside an SVG foreignObject, so the
 * whole screen scales with its column like an image while staying crisp text.
 */
export function Screen({
  width,
  height,
  label,
  className,
  children,
}: {
  width: number;
  height: number;
  label: string;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div role="img" aria-label={label} className={cn("lp-screen", className)} style={{ aspectRatio: `${width} / ${height}` }}>
      <svg viewBox={`0 0 ${width} ${height}`} className="block size-full" aria-hidden>
        <foreignObject x={0} y={0} width={width} height={height}>
          <div className="lp-console" style={{ width, height }}>
            {children}
          </div>
        </foreignObject>
      </svg>
    </div>
  );
}

/* ---------- shared console pieces ------------------------------------------------------ */

type Decision = "decline" | "review" | "approve";
type Status = "open" | "summarizing" | "summarized" | "needs_review" | "escalated" | "closed";

const DECISION: Record<Decision, { label: string; cls: string }> = {
  decline: { label: "Decline", cls: "bg-decline-soft text-decline ring-decline/30" },
  review: { label: "Review", cls: "bg-review-soft text-review ring-review/30" },
  approve: { label: "Approve", cls: "bg-approve-soft text-approve ring-approve/30" },
};

const STATUS: Record<Status, { label: string; dot: string }> = {
  open: { label: "Open", dot: "bg-primary" },
  summarizing: { label: "Summarizing", dot: "bg-advisory" },
  summarized: { label: "Summarized", dot: "bg-advisory" },
  needs_review: { label: "Needs review", dot: "bg-review" },
  escalated: { label: "Escalated", dot: "bg-decline" },
  closed: { label: "Closed", dot: "bg-rule-strong" },
};

function DecisionPill({ d, overridden }: { d: Decision; overridden?: boolean }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={cn("inline-flex h-[22px] items-center rounded px-2 text-[12px] font-medium ring-1 ring-inset", DECISION[d].cls)}>
        {DECISION[d].label}
      </span>
      {overridden ? <span className="text-[11px] text-muted-foreground" title="Approved after review">overridden</span> : null}
    </span>
  );
}

function StatusPill({ s }: { s: Status }) {
  return (
    <span className="inline-flex h-[22px] items-center gap-1.5 rounded-full border border-border px-2 text-[12px] whitespace-nowrap text-foreground">
      <span className={cn("size-1.5 rounded-full", STATUS[s].dot)} />
      {STATUS[s].label}
    </span>
  );
}

function Score({ v, wide = false }: { v: number; wide?: boolean }) {
  const tone = v >= 0.8 ? "bg-chart-decline" : v >= 0.125 ? "bg-chart-review" : "bg-chart-approve";
  return (
    <span className="inline-flex items-center gap-2">
      <span className="w-[42px] font-mono text-[13px] tabular-nums">{v.toFixed(3)}</span>
      <span className={cn("relative h-1.5 rounded-full bg-rule-strong/50", wide ? "w-full" : "w-12")}>
        <span className={cn("absolute inset-y-0 left-0 rounded-full", tone)} style={{ width: `${v * 100}%` }} />
      </span>
    </span>
  );
}

function Brand() {
  return (
    <span className="inline-flex items-center gap-2 text-[15px] font-semibold tracking-tight text-foreground">
      <svg viewBox="0 0 20 20" className="size-5" fill="none">
        <rect x="1" y="1" width="18" height="18" rx="3" fill="var(--primary)" />
        <path d="M6 6h8M6 10h8" stroke="var(--primary-foreground)" strokeOpacity="0.55" strokeWidth="1.5" strokeLinecap="round" />
        <path d="M6 14h5" stroke="var(--primary-foreground)" strokeWidth="1.75" strokeLinecap="round" />
      </svg>
      LedgerGuard
    </span>
  );
}

function TopBar() {
  return (
    <div className="flex h-12 shrink-0 items-center gap-3 border-b border-border bg-surface px-4">
      <Brand />
      <span className="text-[14px] text-muted-foreground">/ Operations console</span>
      <span className="ml-auto inline-flex h-6 items-center gap-1.5 rounded-full border border-border px-2.5 text-[12px] text-muted-foreground">
        <span className="size-1.5 rounded-full bg-primary" />
        Simulated data
      </span>
      <span className="inline-flex items-center gap-2 text-[13px] text-foreground">
        <span className="grid size-6 place-items-center rounded-full bg-accent text-[11px] font-semibold text-accent-foreground">A</span>
        Analyst
        <ChevronDown className="size-3.5 text-muted-foreground" />
      </span>
    </div>
  );
}

const NAV = [
  { label: "Overview", icon: Gauge },
  { label: "Case queue", icon: Inbox, count: "21" },
  { label: "Models", icon: BrainCircuit },
  { label: "Rules", icon: ListChecks },
] as const;

const STATUS_COUNTS: [Status, number][] = [
  ["open", 3],
  ["summarizing", 2],
  ["summarized", 9],
  ["needs_review", 6],
  ["escalated", 1],
  ["closed", 3],
];

function Sidebar({ active }: { active: string }) {
  return (
    <div className="flex w-[184px] shrink-0 flex-col gap-5 border-r border-border bg-surface px-3 py-4">
      <div className="space-y-1.5">
        <p className="px-2 text-[11px] text-muted-foreground">Tenant</p>
        <p className="flex h-8 items-center justify-between rounded-md border border-border px-2 text-[13px]">
          Demo tenant A <ChevronDown className="size-3.5 text-muted-foreground" />
        </p>
      </div>
      <ul className="space-y-0.5">
        {NAV.map(({ label, icon: Icon, ...rest }) => {
          const on = label === active;
          return (
            <li
              key={label}
              className={cn(
                "relative flex h-8 items-center gap-2.5 rounded-md px-2 text-[13px]",
                on ? "bg-accent font-medium text-accent-foreground" : "text-muted-foreground",
              )}
            >
              <Icon className="size-4" />
              {label}
              {"count" in rest ? (
                <span className="ml-auto rounded bg-background/60 px-1.5 font-mono text-[11px] text-foreground">{rest.count}</span>
              ) : null}
            </li>
          );
        })}
      </ul>
      <div className="space-y-1">
        <p className="px-2 text-[11px] text-muted-foreground">Case status</p>
        <ul>
          {STATUS_COUNTS.map(([s, n]) => (
            <li key={s} className="flex h-7 items-center gap-2.5 px-2 text-[13px]">
              <span className={cn("size-1.5 rounded-full", STATUS[s].dot)} />
              {STATUS[s].label}
              <span className="ml-auto font-mono text-[11px] text-muted-foreground">{n}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

function Shell({ active, children }: { active: string; children: ReactNode }) {
  return (
    <div className="flex h-full flex-col bg-background text-foreground">
      <TopBar />
      <div className="flex min-h-0 flex-1">
        <Sidebar active={active} />
        <div className="min-w-0 flex-1 overflow-hidden px-6 py-5">{children}</div>
      </div>
    </div>
  );
}

/* ---------- the case queue ------------------------------------------------------------- */

interface Row {
  id: string;
  age: string;
  merchant: string;
  category: string;
  customer: string;
  amount: string;
  score: number;
  decision: Decision;
  current?: Decision;
  status: Status;
  priority: "P1" | "P2";
  due: string;
  overdue?: boolean;
  owner: string;
}

const ROWS: Row[] = [
  { id: "a3f2c91e", age: "4h 18m ago", merchant: "m_00347", category: "Pharmacy (MCC 5912)", customer: "cus_8f21a0", amount: "2,849.00", score: 0.924, decision: "decline", status: "needs_review", priority: "P1", due: "18m overdue", overdue: true, owner: "analyst-a@demo.example" },
  { id: "e7482ad6", age: "4h 7m ago", merchant: "m_00419", category: "Digital games (MCC 5816)", customer: "cus_0ac788", amount: "389.00", score: 0.871, decision: "decline", status: "escalated", priority: "P1", due: "7m overdue", overdue: true, owner: "Unassigned" },
  { id: "58d46f10", age: "2h 38m ago", merchant: "m_00117", category: "Groceries (MCC 5411)", customer: "cus_b5e402", amount: "1,048.00", score: 0.816, decision: "decline", status: "summarized", priority: "P1", due: "In 1h 22m", owner: "analyst-a@demo.example" },
  { id: "bd8c432f", age: "23h 21m ago", merchant: "m_00058", category: "Restaurants (MCC 5812)", customer: "cus_c17b4d", amount: "1,460.50", score: 0.783, decision: "review", status: "open", priority: "P2", due: "In 39m", owner: "Unassigned" },
  { id: "726eb5af", age: "56m ago", merchant: "m_00218", category: "Bookstores (MCC 5942)", customer: "cus_d92e37", amount: "219.99", score: 0.462, decision: "review", status: "summarized", priority: "P2", due: "In 23h 4m", owner: "b.okafor@demo.example" },
  { id: "413ac9f2", age: "1h 22m ago", merchant: "m_00616", category: "Electronics (MCC 5732)", customer: "cus_31fd3b", amount: "126.75", score: 0.317, decision: "review", status: "summarizing", priority: "P2", due: "In 22h 38m", owner: "Unassigned" },
  { id: "36b82ec1", age: "1h 34m ago", merchant: "m_00915", category: "Electronics (MCC 5732)", customer: "cus_e3251d", amount: "799.00", score: 0.843, decision: "decline", current: "approve", status: "closed", priority: "P1", due: "Closed", owner: "analyst-a@demo.example" },
];

const REASONS = [
  { code: "VELOCITY_5M", text: "Four or more payments by this customer in the previous 5 minutes (card testing)." },
  { code: "AMOUNT_ZSCORE", text: "Amount far above this customer's usual amounts (log-amount z-score >= 3.5)." },
  { code: "SHARED_DEVICE", text: "Four or more distinct customers on this device in 30 days (device ring)." },
];

/** The score scale with the two thresholds marked (review 0.125, decline 0.80). */
function ThresholdBar({ v }: { v: number }) {
  return (
    <div className="space-y-1.5">
      <div className="relative h-2 rounded-full bg-rule-strong/40">
        <span className="absolute inset-y-0 left-0 rounded-full bg-chart-decline" style={{ width: `${v * 100}%` }} />
        {[0.125, 0.8].map((t) => (
          <span key={t} className="absolute -inset-y-1 w-px bg-foreground/80" style={{ left: `${t * 100}%` }} />
        ))}
      </div>
      <div className="relative h-4 font-mono text-[11px] text-muted-foreground">
        <span className="absolute left-0">0</span>
        <span className="absolute -translate-x-1/2" style={{ left: "12.5%" }}>0.125</span>
        <span className="absolute -translate-x-1/2" style={{ left: "80%" }}>0.80</span>
        <span className="absolute right-0">1</span>
      </div>
    </div>
  );
}

function AdvisoryBadge() {
  return (
    <span className="inline-flex h-5 items-center gap-1 rounded border border-dashed border-advisory/60 bg-advisory-soft px-1.5 text-[11px] font-medium text-advisory">
      <Sparkles className="size-3" />
      AI · advisory
    </span>
  );
}

function Preview() {
  return (
    <div className="flex w-[264px] shrink-0 flex-col gap-3.5 rounded-lg border border-border bg-surface p-4">
      <div className="flex items-center gap-2">
        <span className="text-[12px] text-muted-foreground">Case</span>
        <span className="font-mono text-[13px] text-primary">a3f2c91e</span>
        <Copy className="size-3.5 text-muted-foreground" />
      </div>
      <div className="flex gap-2">
        <DecisionPill d="decline" />
        <StatusPill s="needs_review" />
      </div>
      <div>
        <p className="font-mono text-[24px] font-medium tracking-tight tabular-nums">
          2,849.00 <span className="text-[14px] text-muted-foreground">USD</span>
        </p>
        <p className="text-[13px]">
          <span className="font-mono">m_00347</span> · Pharmacy (MCC 5912)
        </p>
        <p className="font-mono text-[12px] text-muted-foreground">cus_8f21a0</p>
      </div>
      <div className="space-y-2 border-t border-border pt-3">
        <p className="flex items-baseline justify-between text-[12px] text-muted-foreground">
          Risk score <span className="font-mono text-[20px] text-foreground">0.924</span>
        </p>
        <ThresholdBar v={0.924} />
      </div>
      <div className="space-y-2">
        <p className="text-[12px] text-muted-foreground">Triggered reasons</p>
        {REASONS.slice(0, 2).map((r) => (
          <div key={r.code}>
            <p className="font-mono text-[11px] text-foreground">{r.code}</p>
            <p className="text-[12px] leading-[16px] text-muted-foreground">{r.text}</p>
          </div>
        ))}
      </div>
      <div className="space-y-1.5 rounded-md border border-dashed border-advisory/45 bg-advisory-soft/60 p-2.5">
        <AdvisoryBadge />
        <p className="text-[12px] leading-[17px]">
          Fourth payment in five minutes from a device shared by six customers, at nine times this customer&apos;s usual amount.
        </p>
      </div>
      <span className="mt-auto grid h-8 place-items-center rounded-md bg-primary text-[13px] font-medium text-primary-foreground">Open case</span>
    </div>
  );
}

const TH = "px-2.5 text-left text-[12px] font-medium text-muted-foreground";

export function QueueScreen() {
  return (
    <Shell active="Case queue">
      <div className="flex h-full flex-col gap-3">
        <div className="flex items-center gap-4">
          <h3 className="text-[20px] font-semibold tracking-tight">Case queue</h3>
          <span className="inline-flex h-6 items-center gap-1.5 rounded-full bg-decline-soft px-2.5 text-[12px] text-decline">
            Overdue <b className="font-mono">2</b>
          </span>
          <span className="inline-flex h-6 items-center gap-1.5 rounded-full bg-review-soft px-2.5 text-[12px] text-review">
            Due within 1 h <b className="font-mono">1</b>
          </span>
        </div>
        <div className="flex gap-5 border-b border-border text-[13px]">
          {["All", "Declined", "Review", "Approved after review", "Escalated 1", "Closed 3"].map((t, i) => (
            <span key={t} className={cn("pb-2", i === 0 ? "border-b-2 border-primary font-medium text-foreground" : "text-muted-foreground")}>
              {t}
            </span>
          ))}
        </div>
        <div className="flex items-center gap-2 text-[13px]">
          <span className="flex h-8 w-60 items-center gap-2 rounded-md border border-input bg-surface px-2.5 text-muted-foreground">
            <Search className="size-3.5" /> Search cases
          </span>
          {["Any status", "Any priority", "Any date"].map((f) => (
            <span key={f} className="flex h-8 items-center gap-1.5 rounded-md border border-input bg-surface px-2.5">
              {f} <ChevronDown className="size-3.5 text-muted-foreground" />
            </span>
          ))}
        </div>
        <div className="flex min-h-0 flex-1 gap-4">
          <div className="min-w-0 flex-1 overflow-hidden rounded-lg border border-border bg-surface">
            <table className="w-full table-fixed text-[13px]">
              <thead className="border-b border-border bg-muted/50">
                <tr className="h-9">
                  <th className={cn(TH, "w-[96px] pl-3")}>Case</th>
                  <th className={TH}>Merchant</th>
                  <th className={cn(TH, "w-[104px] text-right")}>Amount</th>
                  <th className={cn(TH, "w-[104px]")}>Risk</th>
                  <th className={cn(TH, "w-[116px]")}>Engine decision</th>
                  <th className={cn(TH, "w-[112px]")}>Case status</th>
                  <th className={cn(TH, "w-[146px] pr-3")}>Due / owner</th>
                </tr>
              </thead>
              <tbody>
                {ROWS.map((r, i) => (
                  <tr
                    key={r.id}
                    className={cn(
                      "lp-row h-[58px] border-b border-border/70 align-middle last:border-0",
                      i === 0 && "bg-accent/40 shadow-[inset_2px_0_0_var(--primary)]",
                    )}
                    style={{ "--i": i } as CSSProperties}
                  >
                    <td className="pl-3">
                      <p className="font-mono text-primary">{r.id}</p>
                      <p className="text-[11px] text-muted-foreground">{r.age}</p>
                    </td>
                    <td className="px-2.5">
                      <p className="truncate text-[12.5px]">
                        <span className="font-mono">{r.merchant}</span> · {r.category}
                      </p>
                      <p className="font-mono text-[11px] text-muted-foreground">{r.customer}</p>
                    </td>
                    <td className="px-2.5 text-right font-mono whitespace-nowrap tabular-nums">
                      {r.amount} <span className="text-muted-foreground">USD</span>
                    </td>
                    <td className="px-2.5">
                      <Score v={r.score} />
                    </td>
                    <td className="px-2.5">
                      <DecisionPill d={r.decision} overridden={Boolean(r.current)} />
                    </td>
                    <td className="px-2.5">
                      <StatusPill s={r.status} />
                    </td>
                    <td className="pr-3 pl-2.5">
                      <p className="whitespace-nowrap">
                        <b className={cn("font-semibold", r.priority === "P1" ? "text-decline" : "text-review")}>{r.priority}</b>{" "}
                        <span className={r.overdue ? "text-decline" : "text-muted-foreground"}>{r.due}</span>
                      </p>
                      <p className="truncate text-[11px] text-muted-foreground">{r.owner}</p>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Preview />
        </div>
      </div>
    </Shell>
  );
}

/** The queue on a phone: two-line cards, no table. Rendered at its real size (no scaling). */
export function QueuePhone() {
  return (
    <div className="lp-console overflow-hidden rounded-[1.75rem] border-[6px] border-[#1a2229] bg-background text-foreground">
      <div className="flex h-11 items-center gap-2 border-b border-border bg-surface px-3">
        <Brand />
        <span className="ml-auto inline-flex h-6 items-center gap-1.5 rounded-full border border-border px-2 text-[11px] text-muted-foreground">
          <span className="size-1.5 rounded-full bg-primary" />
          Simulated data
        </span>
      </div>
      <div className="space-y-2.5 px-3 py-3">
        <div className="flex items-center gap-2">
          <p className="text-[17px] font-semibold">Case queue</p>
          <span className="ml-auto rounded-full bg-decline-soft px-2 py-0.5 text-[11px] text-decline">Overdue 2</span>
        </div>
        <ul className="divide-y divide-border overflow-hidden rounded-lg border border-border bg-surface">
          {ROWS.slice(0, 4).map((r) => (
            <li key={r.id} className="space-y-1.5 px-3 py-2.5">
              <div className="flex items-center gap-2">
                <span className="font-mono text-[13px] text-primary">{r.id}</span>
                <DecisionPill d={r.decision} />
                <span className="ml-auto font-mono text-[13px] tabular-nums">{r.amount} USD</span>
              </div>
              <div className="flex items-center gap-2 text-[12px] text-muted-foreground">
                <span className="truncate">{r.category}</span>
                <span className={cn("ml-auto shrink-0", r.overdue && "text-decline")}>
                  {r.priority} {r.due}
                </span>
              </div>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/* ---------- the case page ------------------------------------------------------------- */

const CLAIMS = [
  { text: "Fourth payment by this customer within five minutes.", cites: ["VELOCITY_5M", "Features"] },
  { text: "Amount is about nine times the customer's 30-day median.", cites: ["AMOUNT_ZSCORE", "txn 9c01e2b4"] },
  { text: "The device was used by six customers in 30 days.", cites: ["SHARED_DEVICE"] },
];

function Citation({ label }: { label: string }) {
  return (
    <span className="inline-flex h-5 items-center rounded border border-advisory/35 bg-surface px-1.5 font-mono text-[11px] text-advisory">
      {label}
    </span>
  );
}

function SummaryPanel() {
  return (
    <div className="rounded-lg border border-dashed border-advisory/45 bg-advisory-soft/50">
      <div className="flex items-center gap-2.5 border-b border-dashed border-advisory/30 px-4 py-2.5">
        <p className="text-[15px] font-semibold text-advisory">AI summary</p>
        <AdvisoryBadge />
        <span className="ml-auto font-mono text-[11px] text-muted-foreground">gpt-5.4-nano</span>
      </div>
      <div className="space-y-3 px-4 py-3.5">
        <p className="text-[14px] leading-[22px]">
          A burst of payments from a shared device at an amount far above this customer&apos;s history. The engine declined it;
          the evidence supports holding the decline until the customer confirms.
        </p>
        <ul className="divide-y divide-dashed divide-advisory/20 border-y border-dashed border-advisory/20">
          {CLAIMS.map((c) => (
            <li key={c.text} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 py-2">
              <p className="text-[13px]">{c.text}</p>
              <span className="flex shrink-0 gap-1">
                {c.cites.map((x) => (
                  <Citation key={x} label={x} />
                ))}
              </span>
            </li>
          ))}
        </ul>
        <p className="text-[11px] text-muted-foreground">Advisory only. It never changes the decision.</p>
      </div>
    </div>
  );
}

function RiskPanel() {
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
      <p className="flex items-baseline justify-between">
        <span className="text-[13px] font-medium">Risk score</span>
        <span className="font-mono text-[26px] tabular-nums">0.924</span>
      </p>
      <ThresholdBar v={0.924} />
      <div className="space-y-2.5 border-t border-border pt-3">
        {REASONS.map((r) => (
          <div key={r.code}>
            <p className="font-mono text-[12px]">{r.code}</p>
            <p className="text-[12px] leading-[17px] text-muted-foreground">{r.text}</p>
          </div>
        ))}
      </div>
      <p className="font-mono text-[11px] text-muted-foreground">rules@1.1+model@v2+thresholds@1.1</p>
    </div>
  );
}

export function CaseScreen() {
  return (
    <Shell active="Case queue">
      <div className="space-y-4">
        <p className="flex items-center gap-1 text-[13px] text-muted-foreground">
          <ChevronLeft className="size-4" /> Case queue
        </p>
        <div className="flex items-start gap-4 rounded-lg border border-border bg-surface px-5 py-4">
          <div className="space-y-2">
            <div className="flex items-center gap-2.5">
              <span className="font-mono text-[15px]">a3f2c91e</span>
              <Copy className="size-3.5 text-muted-foreground" />
              <DecisionPill d="decline" />
              <StatusPill s="needs_review" />
              <span className="text-[13px]">
                <b className="text-decline">P1</b> <span className="text-decline">18m overdue</span>
              </span>
            </div>
            <p className="font-mono text-[30px] font-medium tracking-tight tabular-nums">
              2,849.00 <span className="text-[16px] text-muted-foreground">USD</span>
            </p>
            <p className="text-[13px] text-muted-foreground">
              <span className="font-mono text-foreground">m_00347</span> · Pharmacy (MCC 5912) · customer{" "}
              <span className="font-mono text-foreground">cus_8f21a0</span>
            </p>
          </div>
          <div className="ml-auto flex items-center gap-2 text-[13px]">
            <span className="flex h-8 items-center gap-2 rounded-md border border-input px-2.5">
              <UserRound className="size-3.5 text-muted-foreground" /> analyst-a@demo.example
            </span>
            <span className="flex h-8 items-center rounded-md border border-input px-3">Escalate</span>
            <span className="flex h-8 items-center rounded-md bg-decline-solid px-3 font-medium text-white">Decline</span>
            <span className="flex h-8 items-center rounded-md bg-approve-solid px-3 font-medium text-white">Approve</span>
          </div>
        </div>
        <div className="flex gap-5 border-b border-border text-[13px]">
          {["Summary", "Evidence", "Related", "Activity"].map((t, i) => (
            <span key={t} className={cn("pb-2", i === 0 ? "border-b-2 border-primary font-medium" : "text-muted-foreground")}>
              {t}
            </span>
          ))}
        </div>
        <div className="grid grid-cols-[minmax(0,1fr)_300px] items-start gap-4">
          <SummaryPanel />
          <RiskPanel />
        </div>
      </div>
    </Shell>
  );
}

/** The case page's two key panels, stacked: the phone and tablet crop. */
export function CasePanels() {
  return (
    <div className="space-y-3 bg-background p-4 text-foreground">
      <SummaryPanel />
      <RiskPanel />
    </div>
  );
}

/* ---------- models and rules ---------------------------------------------------------- */

const MODELS = [
  { name: "lr-v2", algo: "Logistic regression, 13 features", role: "Active", tone: "text-approve", note: "Decides every payment" },
  { name: "lgbm-v3", algo: "LightGBM, pure-Python trees", role: "Shadow", tone: "text-advisory", note: "Scores every decision after commit" },
  { name: "lr-v1", algo: "Logistic regression, 8 features", role: "Inactive", tone: "text-muted-foreground", note: "Kept so old decisions replay" },
];

function ModelsTable() {
  return (
    <div className="overflow-hidden rounded-lg border border-border bg-surface">
      <p className="border-b border-border px-4 py-2.5 text-[14px] font-semibold">Registered models</p>
      <table className="w-full text-[13px]">
        <tbody>
          {MODELS.map((m) => (
            <tr key={m.name} className="h-12 border-b border-border/70 last:border-0">
              <td className="pl-4 font-mono">{m.name}</td>
              <td className="px-3 text-muted-foreground max-sm:pr-4">{m.algo}</td>
              <td className={cn("px-3 font-medium", m.tone)}>{m.role}</td>
              <td className="pr-4 text-muted-foreground max-sm:hidden">{m.note}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** lr-v2's training-time metrics, as stored in the artifact (MODEL_CARD.md, model v2). */
function TrainingTiles() {
  const tiles = [
    ["PR-AUC", "0.8658", "with device features"],
    ["PR-AUC", "0.6713", "same split, without them"],
    ["ROC-AUC", "0.9826", "with device features"],
  ];
  return (
    <div className="rounded-lg border border-border bg-surface">
      <p className="border-b border-border px-4 py-2.5 text-[14px] font-semibold">
        lr-v2, held out at training time <span className="font-normal text-muted-foreground">(synthetic data)</span>
      </p>
      <dl className="grid grid-cols-3 divide-x divide-border">
        {tiles.map(([k, v, d]) => (
          <div key={v} className="px-4 py-3">
            <dt className="text-[12px] text-muted-foreground">{k}</dt>
            <dd className="font-mono text-[22px] tabular-nums">{v}</dd>
            <dd className="text-[12px] text-muted-foreground">{d}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function ScalePanel() {
  return (
    <div className="space-y-3 rounded-lg border border-border bg-surface p-4">
      <p className="text-[14px] font-semibold">From score to decision</p>
      <p className="font-mono text-[12px] text-muted-foreground">combined = model score + soft-rule weights, clamped to 0..1</p>
      <div className="relative h-7 overflow-hidden rounded-md">
        <span className="absolute inset-y-0 left-0 bg-approve-soft" style={{ width: "12.5%" }} />
        <span className="absolute inset-y-0 bg-review-soft" style={{ left: "12.5%", width: "67.5%" }} />
        <span className="absolute inset-y-0 right-0 bg-decline-soft" style={{ width: "20%" }} />
        <span className="absolute inset-y-0 left-2 flex items-center text-[11px] text-approve">Approve</span>
        <span className="absolute inset-y-0 flex items-center text-[11px] text-review" style={{ left: "14%" }}>Review from 0.125</span>
        <span className="absolute inset-y-0 flex items-center text-[11px] text-decline" style={{ left: "81.5%" }}>Decline from 0.80</span>
      </div>
      <p className="text-[12px] text-muted-foreground">Hard rules decline at any score. thresholds@1.1, chosen by a constrained search.</p>
    </div>
  );
}

export function ModelsScreen() {
  return (
    <Shell active="Models">
      <div className="space-y-4">
        <div className="flex items-end gap-4">
          <div>
            <h3 className="text-[20px] font-semibold tracking-tight">Models</h3>
            <p className="text-[13px] text-muted-foreground">What the engine serves now, and what scores beside it.</p>
          </div>
          <span className="ml-auto rounded-md border border-border bg-surface px-3 py-1.5 font-mono text-[12px]">
            rules@1.1+model@v2+thresholds@1.1
          </span>
        </div>
        <TrainingTiles />
        <ModelsTable />
        <ScalePanel />
      </div>
    </Shell>
  );
}

/** Phone and tablet crop of the Models page. */
export function ModelsPanels() {
  return (
    <div className="space-y-3 bg-background p-4 text-foreground">
      <ModelsTable />
      <ScalePanel />
    </div>
  );
}
