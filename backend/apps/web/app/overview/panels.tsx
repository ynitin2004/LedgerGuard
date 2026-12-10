import { Panel, PanelHeader } from "@/components/panel";
import { StatTile, type Change } from "@/components/stat";
import { formatCount, formatShare, STATUS_LABEL } from "@/lib/format";
import { cn } from "@/lib/utils";
import { CASE_ACTIONS, CASE_STATUSES, type CaseAction, type CaseStatus, type Overview } from "@/lib/types";

/* ---------- KPI strip ---------------------------------------------------- */

export function openCases(byStatus: Overview["cases_by_status"]): number {
  return CASE_STATUSES.filter((s) => s !== "closed").reduce((sum, s) => sum + (byStatus[s] ?? 0), 0);
}

function direction(delta: number): Change["direction"] {
  return delta > 0 ? "up" : delta < 0 ? "down" : "flat";
}

/** Relative change of a count: "+12.4%". */
function countChange(cur: number, prev: number, against: string): Change {
  const pct = ((cur - prev) / prev) * 100;
  const rounded = Math.round(pct * 10) / 10;
  return {
    text: rounded === 0 ? "no change" : `${rounded > 0 ? "+" : "−"}${Math.abs(rounded).toFixed(1)}%`,
    direction: direction(rounded),
    against,
  };
}

/** Change of a rate in percentage points: "+0.8 pts" (a relative change of a rate misleads). */
function rateChange(cur: number, prev: number, against: string): Change {
  const pts = Math.round((cur - prev) * 1000) / 10;
  return {
    text: pts === 0 ? "no change" : `${pts > 0 ? "+" : "−"}${Math.abs(pts).toFixed(1)} pts`,
    direction: direction(pts),
    against,
  };
}

/**
 * Four figures for the window. The first three compare with the equally long window before
 * (`previous`, M14) when it had payments; open cases are a current state with no previous
 * figure, so that tile never shows a change.
 */
export function KpiStrip({ overview, windowLabel }: { overview: Overview; windowLabel: string }) {
  const { approve, review, decline } = overview.decisions;
  const total = approve + review + decline;
  const open = openCases(overview.cases_by_status);
  const prev = overview.previous?.decisions;
  const prevTotal = prev ? prev.approve + prev.review + prev.decline : 0;
  const against = `vs previous ${windowLabel}`;
  const comparable = prev !== undefined && prevTotal > 0 && total > 0;
  const noPrevious = prev !== undefined && prevTotal === 0 ? `None in the previous ${windowLabel}` : undefined;

  return (
    <Panel aria-label="Key figures">
      <dl className="grid grid-cols-2 lg:grid-cols-4 lg:divide-x max-lg:[&>div:nth-child(-n+2)]:border-b max-lg:[&>div:nth-child(odd)]:border-r">
        <StatTile
          label="Payments decided"
          value={formatCount(total)}
          change={prev && prevTotal > 0 ? countChange(total, prevTotal, against) : undefined}
          detail={noPrevious ? `Last ${windowLabel}. ${noPrevious}` : `Last ${windowLabel}`}
        />
        <StatTile
          label="Decline rate"
          tone="decline"
          value={formatShare(decline, total)}
          change={comparable ? rateChange(decline / total, prev.decline / prevTotal, against) : undefined}
          detail={`${formatCount(decline)} declined`}
        />
        <StatTile
          label="Review rate"
          tone="review"
          value={formatShare(review, total)}
          change={comparable ? rateChange(review / total, prev.review / prevTotal, against) : undefined}
          detail={`${formatCount(review)} sent to review`}
        />
        <StatTile label="Open cases" value={formatCount(open)} detail="Not closed, any age. No previous figure." />
      </dl>
    </Panel>
  );
}

/* ---------- Horizontal bar list (reasons, actions) ------------------------ */

/**
 * Ranked bars, one series: the label leads, the value sits at the bar's tip column, and the
 * bar is scaled to the largest value. Bars cap at 8px thick with a 4px rounded data end.
 */
function BarList({
  rows,
  mono = false,
  label,
}: {
  rows: { key: string; label: string; value: number }[];
  mono?: boolean;
  label: string;
}) {
  const max = Math.max(1, ...rows.map((r) => r.value));
  return (
    <ul aria-label={label} className="space-y-3">
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1.5">
          <span className={cn("min-w-0 truncate text-sm", mono && "font-mono text-code")} title={r.label}>
            {r.label}
          </span>
          <span className="font-mono text-sm font-medium tabular">{formatCount(r.value)}</span>
          <span aria-hidden className="col-span-2 h-2 overflow-hidden rounded-full bg-muted">
            <span
              className="block h-full rounded-r-[4px] bg-chart-neutral"
              style={{ width: r.value > 0 ? `max(2px, ${(r.value / max) * 100}%)` : 0 }}
            />
          </span>
        </li>
      ))}
    </ul>
  );
}

export function TopReasons({ overview, windowLabel }: { overview: Overview; windowLabel: string }) {
  const rows = overview.top_reasons.map((r) => ({ key: r.code, label: r.code, value: r.count }));
  return (
    <Panel aria-labelledby="reasons-title" className="flex flex-col">
      <PanelHeader id="reasons-title" title="Top reason codes" aside={`Review and decline, last ${windowLabel}`} />
      <div className="flex-1 px-4 py-4 sm:px-5">
        {rows.length ? (
          <BarList rows={rows} mono label="Reason codes by count" />
        ) : (
          <p className="text-sm text-muted-foreground">No review or decline decisions in this window.</p>
        )}
      </div>
    </Panel>
  );
}

const ACTION_NAME: Record<CaseAction, string> = {
  assign: "Assigned",
  note: "Notes added",
  escalate: "Escalated",
  approve: "Approved (override)",
  decline: "Declined (override)",
};

export function AnalystActions({ overview, windowLabel }: { overview: Overview; windowLabel: string }) {
  const rows = CASE_ACTIONS.map((a) => ({ key: a, label: ACTION_NAME[a], value: overview.analyst_actions[a] ?? 0 }));
  const sum = rows.reduce((s, r) => s + r.value, 0);
  return (
    <Panel aria-labelledby="actions-title" className="flex flex-col">
      <PanelHeader
        id="actions-title"
        title="Analyst actions"
        aside={`${formatCount(sum)} in the last ${windowLabel}`}
      />
      <div className="flex-1 px-4 py-4 sm:px-5">
        <BarList rows={rows} label="Analyst actions by type" />
      </div>
    </Panel>
  );
}

/* ---------- Case backlog --------------------------------------------------- */

const STATUS_FILL: Record<CaseStatus, string> = {
  open: "bg-primary",
  summarizing: "bg-advisory/60",
  summarized: "bg-advisory",
  needs_review: "bg-review",
  escalated: "bg-decline",
  closed: "bg-rule-strong",
};

export function CaseBacklog({ overview }: { overview: Overview }) {
  const by = overview.cases_by_status;
  const open = CASE_STATUSES.filter((s) => s !== "closed").map((s) => ({ s, n: by[s] ?? 0 }));
  const openTotal = open.reduce((sum, x) => sum + x.n, 0);
  const closed = by.closed ?? 0;
  return (
    <Panel aria-labelledby="backlog-title" className="flex flex-col">
      <PanelHeader id="backlog-title" title="Case backlog" aside="Every case, any age" />
      <div className="flex-1 space-y-4 px-4 py-4 sm:px-5">
        {openTotal > 0 ? (
          <div
            role="img"
            aria-label={`Open cases by status: ${open
              .filter((x) => x.n)
              .map((x) => `${STATUS_LABEL[x.s]} ${x.n}`)
              .join(", ")}`}
            className="flex h-3 gap-0.5 overflow-hidden rounded-full"
          >
            {open
              .filter((x) => x.n > 0)
              .map((x) => (
                <span
                  key={x.s}
                  title={`${STATUS_LABEL[x.s]}: ${formatCount(x.n)}`}
                  className={cn("h-full min-w-1", STATUS_FILL[x.s])}
                  style={{ flexGrow: x.n, flexBasis: 0 }}
                />
              ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">No open cases.</p>
        )}
        <dl className="divide-y text-sm">
          {[...open, { s: "closed" as const, n: closed }].map(({ s, n }) => (
            <div key={s} className="flex h-9 items-center gap-2.5">
              <span aria-hidden className={cn("size-2 rounded-full", STATUS_FILL[s])} />
              <dt className={cn(n === 0 || s === "closed" ? "text-muted-foreground" : "text-foreground")}>
                {STATUS_LABEL[s]}
              </dt>
              <dd className="ml-auto font-mono tabular">{formatCount(n)}</dd>
            </div>
          ))}
        </dl>
      </div>
    </Panel>
  );
}

/* ---------- LLM budget (admin) -------------------------------------------- */

/**
 * Spend against the all-time cap. The ledger stores exact decimals; the meter's width is a
 * display ratio only. Fill goes accent -> review -> decline as the cap gets close.
 */
export function LlmBudget({ llm }: { llm: NonNullable<Overview["llm"]> }) {
  const spend = Number(llm.spend_usd);
  const budget = Number(llm.budget_usd);
  const ratio = budget > 0 ? Math.min(1, spend / budget) : 0;
  const fill = ratio >= 0.9 ? "bg-decline" : ratio >= 0.75 ? "bg-review" : "bg-primary";
  const usd = (v: string) => `$${Number(v).toFixed(Number(v) < 1 ? 6 : 2)}`;
  return (
    <Panel aria-labelledby="llm-title" className="flex flex-col">
      <PanelHeader id="llm-title" title="LLM spend" aside="Admin only, all-time ledger" />
      <div className="flex-1 space-y-4 px-4 py-4 sm:px-5">
        <p className="flex flex-wrap items-baseline gap-x-2">
          <span className="font-mono text-figure font-medium tracking-tight">{usd(llm.spend_usd)}</span>
          <span className="text-sm text-muted-foreground">of a ${budget.toFixed(2)} cap</span>
        </p>
        <div
          role="meter"
          aria-label="LLM spend against the budget"
          aria-valuemin={0}
          aria-valuemax={budget}
          aria-valuenow={spend}
          aria-valuetext={`${usd(llm.spend_usd)} of $${budget.toFixed(2)}, ${(ratio * 100).toFixed(1)}%`}
          className="h-2 overflow-hidden rounded-full bg-primary/15"
        >
          <div className={cn("h-full rounded-full", fill)} style={{ width: `max(4px, ${ratio * 100}%)` }} />
        </div>
        <p className="text-xs text-muted-foreground">
          {(ratio * 100).toFixed(1)}% used. Each call reserves its worst-case cost before it is sent; the daily cap
          is separate.
        </p>
      </div>
    </Panel>
  );
}
