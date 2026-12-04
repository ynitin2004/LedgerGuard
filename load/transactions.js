// Hot path: POST /v1/transactions at a constant arrival rate (scenario "hot"), and the
// same traffic held for longer (scenario "soak": RATE=100 DURATION=10m via the runners).
// k6 runs from the pinned Docker image grafana/k6:1.7.0 (ADR-010).
//
// Env: BASE_URL, API_KEY (a client seeded by scripts/seed_history.py), CUSTOMERS,
//      RATE (req/s, default 200), DURATION (default 60s).
import { check } from 'k6';
import { SUMMARY_STATS, postPayment, requireReady } from './lib.js';

const RATE = parseInt(__ENV.RATE || '200', 10);
const DURATION = __ENV.DURATION || '60s';

export const options = {
  scenarios: {
    hot_path: {
      executor: 'constant-arrival-rate',
      rate: RATE,
      timeUnit: '1s',
      duration: DURATION,
      preAllocatedVUs: 100,
      maxVUs: 400,
    },
  },
  // Plan acceptance (M2): 200 RPS locally with p99 < 100 ms.
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(99)<100'],
  },
  summaryTrendStats: SUMMARY_STATS,
};

export function setup() {
  requireReady();
}

export default function () {
  const res = postPayment();
  check(res, {
    'status is 201': (r) => r.status === 201,
    'has decision': (r) => r.status === 201 && r.json('decision') !== null,
  });
}
