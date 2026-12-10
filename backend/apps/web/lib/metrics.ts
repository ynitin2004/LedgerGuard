/**
 * Readers for model metrics. Artifacts differ by algorithm and version (lr-v1 has no device
 * comparison, the LightGBM challenger has no policy block), so every number is read without
 * trusting the shape: a missing or non-numeric value is null and renders as "—".
 */

/** A nested number (`["policy", "decline", "precision"]`), or null. */
export function metric(source: unknown, path: string[]): number | null {
  let cur: unknown = source;
  for (const key of path) {
    if (typeof cur !== "object" || cur === null) return null;
    cur = (cur as Record<string, unknown>)[key];
  }
  return typeof cur === "number" && Number.isFinite(cur) ? cur : null;
}

/** A string or number field as text, or null. */
export function text(source: Record<string, unknown>, key: string): string | null {
  const v = source[key];
  return typeof v === "string" || typeof v === "number" ? String(v) : null;
}

/** F1 from precision and recall; null when either is missing or both are 0. */
export function f1(precision: number | null, recall: number | null): number | null {
  if (precision === null || recall === null || precision + recall === 0) return null;
  return (2 * precision * recall) / (precision + recall);
}

export const fixed = (v: number | null, digits: number) => (v === null ? "—" : v.toFixed(digits));
export const pct = (v: number | null, digits = 1) => (v === null ? "—" : `${(v * 100).toFixed(digits)}%`);

const DAY_MS = 86_400_000;

/**
 * Which weeks of a weekly-metrics run are complete. Payments younger than `maturity_days`
 * at the cutoff are left out, so a week is complete only when it ends by
 * `cutoff - maturity_days`; a later week holds only the payments up to that moment
 * (`maturedUntil`, epoch ms). The numbers themselves are unchanged; this only says how
 * much of the week they cover.
 */
export function weekCoverage(run: { cutoff: string; maturity_days: number }) {
  const maturedUntil = Date.parse(run.cutoff) - run.maturity_days * DAY_MS;
  const isPartial = (weekStart: string) => Date.parse(`${weekStart}T00:00:00Z`) + 7 * DAY_MS > maturedUntil;
  return { maturedUntil, isPartial };
}
