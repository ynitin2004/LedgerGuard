import { bandMeaning, bandOf, formatScore, type Band, type Thresholds } from "@/lib/score";
import { cn } from "@/lib/utils";

const MARK: Record<Band, string> = {
  low: "bg-chart-approve",
  medium: "bg-chart-review",
  high: "bg-chart-decline",
};

const INK: Record<Band, string> = {
  low: "text-approve",
  medium: "text-review",
  high: "text-decline",
};

const PANEL_BAND: Record<Band, string> = {
  low: "Below the review cut-off",
  medium: "Review band",
  high: "Decline band",
};

function fmtCut(t: number): string {
  return t.toFixed(3).replace(/0+$/, "").replace(/\.$/, "").padEnd(4, "0");
}

/**
 * The engine's combined score on its 0-1 scale.
 *
 *  `row`:   0.924 ▕━━━━━━━━━━━━━▏      (queue rows: the figure and a small bar, no band word;
 *                                       the band is in the title and for screen readers)
 *  `panel`: a large figure over the full scale, its three zones (approve, review, decline)
 *           split at the served thresholds, a marker at the score and labelled cut-offs.
 */
export function ScoreMeter({
  score,
  thresholds,
  variant = "row",
  className,
}: {
  score: number | null;
  thresholds: Thresholds | null;
  variant?: "row" | "panel";
  className?: string;
}) {
  if (score === null) {
    return <span className={cn("text-sm text-muted-foreground", className)}>No score</span>;
  }
  const s = Math.min(1, Math.max(0, score));
  const band = thresholds ? bandOf(score, thresholds) : null;
  const meaning = band && thresholds ? bandMeaning(band, thresholds) : "Thresholds unavailable";

  if (variant === "row") {
    return (
      <span className={cn("inline-flex flex-col gap-1", className)} title={meaning}>
        <span className={cn("font-mono text-code font-medium tabular", band ? INK[band] : "text-foreground")}>
          {formatScore(score)}
        </span>
        <span aria-hidden className="relative block h-1 w-14 rounded-full bg-rule-strong/45">
          <span
            className={cn("absolute inset-y-0 left-0 rounded-full", band ? MARK[band] : "bg-chart-neutral")}
            style={{ width: `max(3px, ${s * 100}%)` }}
          />
        </span>
        <span className="sr-only">, {meaning}</span>
      </span>
    );
  }

  const r = thresholds ? Math.min(1, thresholds.review_threshold) : null;
  const d = thresholds ? Math.min(1, thresholds.decline_threshold) : null;

  return (
    <div className={cn("space-y-2", className)}>
      <div className="flex items-end justify-between gap-3">
        <p className="leading-none">
          <span className="font-mono text-figure font-medium tracking-tight tabular">{formatScore(score)}</span>
          <span className="ml-1 font-mono text-xs text-muted-foreground">/ 1</span>
        </p>
        {band ? <span className={cn("text-sm font-medium", INK[band])}>{PANEL_BAND[band]}</span> : null}
      </div>
      <div aria-hidden className="relative pt-1 pb-1">
        <div className="flex h-1.5 gap-0.5 overflow-hidden rounded-full">
          {r !== null && d !== null ? (
            <>
              <span className="bg-chart-approve/45" style={{ width: `${r * 100}%` }} />
              <span className="bg-chart-review/45" style={{ width: `${(d - r) * 100}%` }} />
              <span className="flex-1 bg-chart-decline/45" />
            </>
          ) : (
            <span className="flex-1 bg-rule-strong/45" />
          )}
        </div>
        <span
          className="absolute top-0 h-3.5 w-1 -translate-x-1/2 rounded-full bg-foreground shadow-[0_0_0_2px_var(--surface)]"
          style={{ left: `${s * 100}%` }}
        />
      </div>
      {r !== null && d !== null ? (
        <div aria-hidden className="relative h-4 font-mono text-2xs text-muted-foreground tabular">
          <span className="absolute left-0">0</span>
          <span className="absolute -translate-x-1/2" style={{ left: `${r * 100}%` }}>
            {fmtCut(r)}
          </span>
          <span className="absolute -translate-x-1/2" style={{ left: `${d * 100}%` }}>
            {fmtCut(d)}
          </span>
          <span className="absolute right-0">1.0</span>
        </div>
      ) : null}
      <p className="text-xs text-muted-foreground">{meaning}</p>
    </div>
  );
}
