// Shared pieces of the k6 suite (M6). Every scenario reports p50 / p93 / p97 / p99
// (standing rule, docs/BENCHMARK.md) and writes a summary JSON via --summary-export.
import http from 'k6/http';

export const BASE_URL = __ENV.BASE_URL || 'http://host.docker.internal:8000';
// Several API replicas (scripts/scale_test.py): each VU sticks to one, spread evenly.
// k6 resolves a single hostname once and keeps its connections, so DNS round-robin
// alone would send nearly everything to one replica.
const URLS = (__ENV.BASE_URLS || BASE_URL).split(',').filter((u) => u);
export function baseUrl() {
  return URLS[__VU % URLS.length];
}
export const API_KEY = __ENV.API_KEY;
export const CUSTOMERS = parseInt(__ENV.CUSTOMERS || '2000', 10);
export const SUMMARY_STATS = ['avg', 'min', 'med', 'p(90)', 'p(93)', 'p(95)', 'p(97)', 'p(99)', 'max'];
const MCCS = ['5411', '5812', '5541', '5999', '4111', '5691', '5912', '5814'];

export function pick(n) {
  return Math.floor(Math.random() * n);
}

export function requireReady() {
  if (!API_KEY) throw new Error('API_KEY is required (see load/README.md)');
  for (const url of URLS) {
    const ready = http.get(`${url}/readyz`);
    if (ready.status !== 200) throw new Error(`${url} not ready: ${ready.status} ${ready.body}`);
  }
}

// One payment from a seeded customer (scripts/seed_history.py creates cus_00000..).
export function postPayment() {
  const body = JSON.stringify({
    merchant_id: `m_${String(pick(400)).padStart(5, '0')}`,
    merchant_category: MCCS[pick(MCCS.length)],
    customer_token: `cus_${String(pick(CUSTOMERS)).padStart(5, '0')}`,
    amount_minor: 500 + pick(9500),
    currency: 'USD',
  });
  return http.post(`${baseUrl()}/v1/transactions`, body, {
    headers: {
      'Content-Type': 'application/json',
      'X-API-Key': API_KEY,
      'Idempotency-Key': `k6-${__VU}-${__ITER}-${Date.now()}-${pick(1e9)}`,
    },
    tags: { endpoint: 'create_transaction' },
  });
}
