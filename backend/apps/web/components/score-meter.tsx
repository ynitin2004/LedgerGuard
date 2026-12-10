import { BAND_LABEL, bandMeaning, bandOf, formatScore, type Band, type Thresholds } from "@/lib/score";
import { cn } from "@/lib/utils";

const MARK: Record<Band, string> = {
  low: "bg-chart-approve",
  medium: "bg-chart-review",
  high: "bg-chart-decline",
};

/**
 * The engine's combined score on its 0-1 scale, with the review and decline thresholds
 * drawn as ticks: the reader sees how far past a threshold a case sits, not only a label.
 * The band word sits beside the figure, so colour is never the only cue.
 *
 *  `row`:   0.55 ▕━━━━━━│━━━━━━━━━│━━━▏ Medium   (queue rows)
 *  `panel`: a large figure over a full-width scale with labelled thresholds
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

  const scale = (
    <span aria-hidden className={cn("relative block rounded-full bg-rule-strong/45", variant === "row" ? "h-1.5" : "h-2")}>
      <span
        className={cn("absolute inset-y-0 left-0 rounded-full", band ? MARK[band] : "bg-chart-neutral")}
        style={{ width: `max(3px, ${s * 100}%)` }}
      />
      {thresholds
        ? [thresholds.review_threshold, thresholds.decline_threshold].map((t) => (
            <span
              key={t}
              className={cn(
                "absolute w-px -translate-x-1/2 bg-foreground/70",
                variant === "row" ? "-inset-y-0.5" : "-inset-y-1",
              )}
              style={{ left: `${Math.min(1, t) * 100}%` }}
            />
          ))
        : null}
    </span>
  );

  if (variant === "row") {
    return (
      <span className={cn("inline-flex items-center gap-2", className)} title={meaning}>
        <span className="w-9 font-mono text-code font-medium tabular">{formatScore(score)}</span>
        <span className="w-12 shrink-0">{scale}</span>
        {band ? <span className="text-xs text-muted-foreground">{BAND_LABEL[band]}</span> : null}
        <span className="sr-only">, {meaning}</span>
      </span>
    );
  }

  return (
    <div className={cn("space-y-2.5", className)}>
      <div className="flex items-baseline justify-between gap-3">
        <span className="font-mono text-figure font-medium tracking-tight tabular">{formatScore(score)}</span>
        {band ? (
          <span className="inline-flex items-center gap-1.5 text-sm">
            <span aria-hidden className={cn("size-2 rounded-[2px]", MARK[band])} />
            {BAND_LABEL[band]} band
          </span>
        ) : null}
      </div>
      {scale}
      {thresholds ? (
        <div aria-hidden className="relative h-4 font-mono text-2xs text-muted-foreground tabular">
          {[thresholds.review_threshold, thresholds.decline_threshold].map((t, i) => (
            <span
              key={t}
              className={cn("absolute whitespace-nowrap", t < 0.2 ? "" : t > 0.8 ? "-translate-x-full" : "-translate-x-1/2")}
              style={{ left: `${Math.min(1, t) * 100}%` }}
            >
              {i === 0 ? "review" : "decline"} {t}
            </span>
          ))}
        </div>
      ) : null}
      <p className="text-xs text-muted-foreground">{meaning}</p>
    </div>
  );
}
