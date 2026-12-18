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

/**
 * How a user id reads in the console: "You", the analyst's email from the directory
 * (GET /v1/analysts), or the first 8 characters of the id when the directory doesn't know
 * them (admins are not in it; analysts appear after their first sign-in).
 */
export function personLabel(id: string, me: string, emails: ReadonlyMap<string, string>): string {
  if (id === me) return "You";
  return emails.get(id) ?? shortId(id);
}

/** user_id -> email, from the analyst directory. */
export function emailMap(analysts: readonly { user_id: string; email: string | null }[]): Map<string, string> {
  return new Map(analysts.filter((a) => a.email).map((a) => [a.user_id, a.email as string]));
}

/**
 * ISO 18245 merchant category codes the synthetic traffic uses (backend synthetic.py) plus a
 * few common ones. Unknown codes read as "MCC 1234".
 */
const MCC_NAME: Record<string, string> = {
  "4111": "Commuter transport",
  "4121": "Taxis and rideshare",
  "4511": "Airlines",
  "4814": "Telecom services",
  "4829": "Money transfer",
  "4900": "Utilities",
  "5045": "Computers and software",
  "5311": "Department stores",
  "5411": "Groceries",
  "5541": "Fuel stations",
  "5651": "Family clothing",
  "5691": "Clothing",
  "5732": "Electronics",
  "5812": "Restaurants",
  "5814": "Fast food",
  "5816": "Digital games",
  "5912": "Pharmacy",
  "5942": "Bookstores",
  "5944": "Jewelry",
  "5999": "Retail, other",
  "6011": "ATM cash",
  "6051": "Crypto and quasi-cash",
  "7011": "Hotels",
  "7995": "Gambling",
};

/** "Pharmacy (MCC 5912)", or "MCC 1234" when the code isn't in the table. */
export function mccLabel(mcc: string | null | undefined): string | null {
  if (!mcc) return null;
  const name = MCC_NAME[mcc];
  return name ? `${name} (MCC ${mcc})` : `MCC ${mcc}`;
}

/** Short category name only ("Pharmacy"), or "MCC 1234". */
export function mccName(mcc: string | null | undefined): string | null {
  if (!mcc) return null;
  return MCC_NAME[mcc] ?? `MCC ${mcc}`;
}

/** "2,849.00 USD": amount and ISO code, for dense right-aligned columns. Exact, no floats. */
export function formatAmountCode(amountMinor: unknown, currency: unknown): string {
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
    const n = new Intl.NumberFormat(LOCALE, {
      minimumFractionDigits: digits,
      maximumFractionDigits: digits,
    }).format(decimal as Intl.StringNumericLiteral);
    return `${n} ${code}`;
  } catch {
    return `${String(amountMinor)} ${code || "?"} (minor units)`;
  }
}

const relUnits: [number, string][] = [
  [86_400_000, "d"],
  [3_600_000, "h"],
  [60_000, "m"],
];

/** "4h 18m ago", "56m ago", "3d ago": compact age against `now` (request time). */
export function formatAgo(iso: string | null, now: number): string {
  if (!iso) return "—";
  const t = Date.parse(iso);
  if (Number.isNaN(t)) return "—";
  let ms = Math.max(0, now - t);
  if (ms < 60_000) return "just now";
  const parts: string[] = [];
  for (const [size, unit] of relUnits) {
    if (ms >= size && parts.length < 2) {
      parts.push(`${Math.floor(ms / size)}${unit}`);
      ms %= size;
    }
    if (unit === "d" && parts.length) break; // days alone are precise enough
  }
  return `${parts.join(" ")} ago`;
}
