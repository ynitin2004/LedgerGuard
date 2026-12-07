import "server-only";

/**
 * Server-only reads from Prometheus for the overview's system-health panel. These numbers
 * are system-wide (every tenant, every API process), and the page labels them so. The
 * queries are the ones the Grafana dashboard uses. A value Prometheus returns as NaN, or no
 * series at all, means "no recent traffic" and is shown that way: never as zero, never
 * invented.
 */
const PROMETHEUS_URL = process.env.LG_PROMETHEUS_URL ?? "http://127.0.0.1:9090";
const TIMEOUT_MS = 2500;

const HOT_PATH = 'http_method="POST",http_target="/v1/transactions"';
const latency = (q: number) =>
  `histogram_quantile(${q}, sum by (le) (rate(ledgerguard_http_server_duration_milliseconds_bucket{${HOT_PATH}}[5m])))`;

export const QUERIES = {
  throughput: "sum(rate(ledgerguard_decisions_total[1m]))",
  p50: latency(0.5),
  p93: latency(0.93),
  p97: latency(0.97),
  p99: latency(0.99),
  outboxBacklog: "max(ledgerguard_outbox_backlog)",
  consumerLag: "ledgerguard:consumer_lag:sum",
} as const;

export const PERCENTILES = ["p50", "p93", "p97", "p99"] as const;
export type Percentile = (typeof PERCENTILES)[number];

/** A finite reading, or null when Prometheus has no recent data for it. */
export type Reading = number | null;

export interface SystemHealth {
  ok: true;
  /** Decisions per second over the last minute. */
  throughput: Reading;
  /** Hot-path (POST /v1/transactions) latency in ms over the last 5 minutes. */
  latency: Record<Percentile, Reading>;
  outboxBacklog: Reading;
  /** Kafka consumer lag, summed per consumer group. */
  consumers: { name: string; lag: Reading }[];
}

export type SystemHealthResult = SystemHealth | { ok: false; reason: string };

interface VectorSample {
  metric: Record<string, string>;
  value: [number, string];
}

async function query(expr: string): Promise<VectorSample[]> {
  const url = `${PROMETHEUS_URL}/api/v1/query?query=${encodeURIComponent(expr)}`;
  const res = await fetch(url, { cache: "no-store", signal: AbortSignal.timeout(TIMEOUT_MS) });
  if (!res.ok) throw new Error(`Prometheus answered ${res.status}`);
  const body = (await res.json()) as {
    status: string;
    data?: { resultType: string; result: VectorSample[] };
  };
  if (body.status !== "success" || body.data?.resultType !== "vector") {
    throw new Error("Unexpected Prometheus response");
  }
  return body.data.result;
}

function reading(sample: VectorSample | undefined): Reading {
  if (!sample) return null;
  const n = Number(sample.value[1]);
  return Number.isFinite(n) ? n : null;
}

/** All health readings in parallel. Any transport failure makes the whole panel unavailable. */
export async function getSystemHealth(): Promise<SystemHealthResult> {
  try {
    const [throughput, p50, p93, p97, p99, backlog, lag] = await Promise.all([
      query(QUERIES.throughput),
      query(QUERIES.p50),
      query(QUERIES.p93),
      query(QUERIES.p97),
      query(QUERIES.p99),
      query(QUERIES.outboxBacklog),
      query(QUERIES.consumerLag),
    ]);
    return {
      ok: true,
      throughput: reading(throughput[0]),
      latency: {
        p50: reading(p50[0]),
        p93: reading(p93[0]),
        p97: reading(p97[0]),
        p99: reading(p99[0]),
      },
      outboxBacklog: reading(backlog[0]),
      consumers: lag
        .map((s) => ({ name: s.metric.consumer ?? "unknown", lag: reading(s) }))
        .sort((a, b) => a.name.localeCompare(b.name)),
    };
  } catch (err) {
    return { ok: false, reason: err instanceof Error ? err.message : "Prometheus is unreachable" };
  }
}
