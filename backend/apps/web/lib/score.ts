/**
 * The score band of a case. Not invented: it is where the engine's combined score falls
 * against the thresholds the engine serves now (GET /v1/risk/config). A case decided under
 * older thresholds can fall in another band than its decision; a hard rule declines at any
 * score. So the band is always shown next to the decision, never instead of it.
 */
export interface Thresholds {
  version: string;
  review_threshold: number;
  decline_threshold: number;
}

export type Band = "low" | "medium" | "high";

export const BAND_LABEL: Record<Band, string> = { low: "Low", medium: "Medium", high: "High" };

export function bandOf(score: number, t: Thresholds): Band {
  if (score >= t.decline_threshold) return "high";
  if (score >= t.review_threshold) return "medium";
  return "low";
}

/** One sentence that says where the band comes from (titles and screen readers). */
export function bandMeaning(band: Band, t: Thresholds): string {
  const r = t.review_threshold.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
  const d = t.decline_threshold.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
  const at = `thresholds@${t.version}`;
  if (band === "high") return `At or above the decline threshold ${d} (${at})`;
  if (band === "medium") return `Between the review threshold ${r} and the decline threshold ${d} (${at})`;
  return `Below the review threshold ${r} (${at})`;
}

/** Scores print with three decimals: the review cut-off (0.125) needs the third digit. */
export function formatScore(score: number): string {
  return score.toFixed(3);
}
