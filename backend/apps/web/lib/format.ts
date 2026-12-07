/**
 * Display helpers. Pure functions, safe on server and client.
 *
 * Money is integer minor units + ISO currency. It is never divided as a float: the
 * minor-unit integer is turned into an exact decimal string and handed to
 * Intl.NumberFormat, which formats decimal strings without rounding through a double.
 */
import type { CaseStatus, Decision, EvidenceItem, Priority } from "@/lib/types";

const LOCALE = "en-US";

const fractionDigitsCache = new Map<string, number>();

function minorDigits(currency: string): number {
  let digits = fractionDigitsCache.get(currency);
  if (digits === undefined) {
    digits =
      new Intl.NumberFormat(LOCALE, { style: "currency", currency }).resolvedOptions()
        .maximumFractionDigits ?? 2;
    fractionDigitsCache.set(currency, digits);
  }
  return digits;
}

/** Exact decimal string for an integer amount of minor units ("-123" EUR -> "-1.23"). */
export function minorToDecimalString(amountMinor: number | bigint | string, digits: number): string {
  const raw = BigInt(amountMinor);
  const negative = raw < BigInt(0);
  const abs = (negative ? -raw : raw).toString();
  if (digits === 0) return `${negative ? "-" : ""}${abs}`;
  const padded = abs.padStart(digits + 1, "0");
  const whole = padded.slice(0, -digits);
  const fraction = padded.slice(-digits);
  return `${negative ? "-" : ""}${whole}.${fraction}`;
}

/** "€1,240.00". Falls back to "1240 XYZ (minor units)" for an unknown currency code. */
export function formatMoney(amountMinor: unknown, currency: unknown): string {
  if (
    (typeof amountMinor !== "number" || !Number.isInteger(amountMinor)) &&
    typeof amountMinor !== "string"
  ) {
    return "—";
  }
  const code = typeof currency === "string" ? currency.toUpperCase() : "";
  try {
    const digits = minorDigits(code);
    const decimal = minorToDecimalString(amountMinor, digits);
    return new Intl.NumberFormat(LOCALE, { style: "currency", currency: code }).format(
      decimal as Intl.StringNumericLiteral,
    );
  } catch {
    return `${String(amountMinor)} ${code || "?"} (minor units)`;
  }
}

const relative = new Intl.RelativeTimeFormat(LOCALE, { numeric: "always", style: "narrow" });

/** Compact age for queue scanning: "45s", "12m", "3h", "4d". */
export function formatAge(iso: string, now: number): string {
  const ms = Math.max(0, now - Date.parse(iso));
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h`;
  return `${Math.floor(h / 24)}d`;
}

/** Long, unambiguous form for titles and screen readers: "3 hours ago". */
export function formatAgeLong(iso: string, now: number): string {
  const s = Math.round((Date.parse(iso) - now) / 1000);
  const abs = Math.abs(s);
  if (abs < 60) return relative.format(s, "second");
  if (abs < 3600) return relative.format(Math.round(s / 60), "minute");
  if (abs < 172800) return relative.format(Math.round(s / 3600), "hour");
  return relative.format(Math.round(s / 86400), "day");
}

const dateTime = new Intl.DateTimeFormat(LOCALE, {
  year: "numeric",
  month: "short",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
  timeZone: "UTC",
  timeZoneName: "short",
});

/** "Dec 7, 2026, 14:03 UTC". Always UTC so server and browser render the same text. */
export function formatDateTime(iso: string | null): string {
  if (!iso) return "—";
  const t = Date.parse(iso);
  return Number.isNaN(t) ? iso : dateTime.format(t);
}

/** First 8 characters of a UUID, for dense display. Always pair with the full id in a title. */
export function shortId(id: string): string {
  return id.slice(0, 8);
}

export const STATUS_LABEL: Record<CaseStatus, string> = {
  open: "Open",
  summarizing: "Summarizing",
  summarized: "Summarized",
  needs_review: "Needs review",
  escalated: "Escalated",
  closed: "Closed",
};

export const DECISION_LABEL: Record<Decision, string> = {
  decline: "Declined",
  review: "Review",
  approve: "Approved",
};

export const PRIORITY_LABEL: Record<Priority, string> = {
  1: "P1",
  2: "P2",
};

export const PRIORITY_MEANING: Record<Priority, string> = {
  1: "Declined by the engine",
  2: "Sent to review",
};

export const ACTION_LABEL = {
  assign: "Assigned",
  note: "Note",
  escalate: "Escalated",
  approve: "Approved (override)",
  decline: "Declined (override)",
} as const;

/** Stable, URL-safe DOM id for an evidence item ("txn:ab-12" -> "ev-txn_ab-12"). */
export function evidenceAnchor(id: string): string {
  return `ev-${id.replace(/[^A-Za-z0-9_-]/g, "_")}`;
}

/**
 * Short label for a citation chip. The full id goes in the chip's title.
 * `<decision>:SCORES` -> "Scores", `<decision>:HIGH_AMOUNT` -> "HIGH_AMOUNT",
 * `txn:<uuid>` -> "txn 1a2b3c4d", `merchant:<id>:<hash>` -> "merchant m_42", `kb:<chunk>` -> "kb <chunk>".
 */
export function citationLabel(id: string): string {
  const [head, ...rest] = id.split(":");
  if (head === "txn") return `txn ${shortId(rest.join(":"))}`;
  if (head === "merchant") return `merchant ${rest[0] ?? ""}`.trim();
  if (head === "kb") return `kb ${rest.join(":")}`;
  const tail = rest.join(":");
  if (tail === "SCORES") return "Scores";
  if (tail === "FEATURES") return "Features";
  return tail || id;
}

/** Finds the payment evidence item (the transaction under investigation). */
export function paymentOf(evidence: EvidenceItem[]): EvidenceItem | undefined {
  return evidence.find((e) => e.kind === "payment");
}

/** Humanizes a snake_case feature or field name: "amount_z_score" -> "amount z score". */
export function humanizeKey(key: string): string {
  return key.replace(/_/g, " ");
}

/** Plain-text rendering of a scalar evidence value. */
export function formatValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "boolean") return value ? "yes" : "no";
  if (typeof value === "number") return String(value);
  if (typeof value === "string") return value;
  return JSON.stringify(value);
}

const integer = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 });
const compact = new Intl.NumberFormat(LOCALE, { notation: "compact", maximumFractionDigits: 1 });

/** "1,284". */
export function formatCount(n: number): string {
  return integer.format(n);
}

/** Axis ticks: in full under 10,000, compact above ("12K"). */
export function formatTick(n: number): string {
  return Math.abs(n) < 10_000 ? integer.format(n) : compact.format(n);
}

/** Share of a whole as "17.9%"; "—" when the whole is zero. */
export function formatShare(part: number, whole: number): string {
  if (whole <= 0) return "—";
  return `${((part / whole) * 100).toFixed(1)}%`;
}

/** Latency: "12.5 ms", "195 ms" (three significant figures at most). */
export function formatMs(ms: number): string {
  if (ms >= 100) return `${Math.round(ms).toLocaleString(LOCALE)} ms`;
  if (ms >= 10) return `${ms.toFixed(1)} ms`;
  return `${ms.toFixed(2)} ms`;
}

/** Hour label in UTC: "14:00". */
export function formatHourUtc(ms: number): string {
  return new Date(ms).toISOString().slice(11, 16);
}

const dayUtc = new Intl.DateTimeFormat(LOCALE, { month: "short", day: "numeric", timeZone: "UTC" });

/** Day label in UTC: "Dec 7". */
export function formatDayUtc(ms: number): string {
  return dayUtc.format(ms);
}
