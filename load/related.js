// Related-graph read (M11): GET /v1/investigations/{id}/related, the analyst's two-hop
// device graph (customer -> devices -> customers, one API client, 30 days).
// setup() pages through the tenant's case queue and keeps up to CASES case IDs; the
// scenario then requests their graphs at a constant arrival rate.
//
// Env: BASE_URL, ANALYST_TOKEN (scripts/mint_dev_jwt.py --role analyst --tenant-id <uuid>),
//      RATE (req/s, default 20), DURATION (default 60s), CASES (default 1000).
import http from 'k6/http';
import { check } from 'k6';
import { BASE_URL, SUMMARY_STATS, pick } from './lib.js';

const TOKEN = __ENV.ANALYST_TOKEN;
const CASES = parseInt(__ENV.CASES || '1000', 10);
const HEADERS = { headers: { Authorization: `Bearer ${TOKEN}` } };

export const options = {
  scenarios: {
    related: {
      executor: 'constant-arrival-rate',
      rate: parseInt(__ENV.RATE || '20', 10),
      timeUnit: '1s',
      duration: __ENV.DURATION || '60s',
      preAllocatedVUs: 20,
      maxVUs: 100,
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    // Always true: only makes k6 report the related requests apart from setup's paging.
    'http_req_duration{endpoint:related}': ['max>=0'],
  },
  summaryTrendStats: SUMMARY_STATS,
};

export function setup() {
  if (!TOKEN) throw new Error('ANALYST_TOKEN is required (see load/README.md)');
  const ids = [];
  let cursor = null;
  while (ids.length < CASES) {
    const page = http.get(
      `${BASE_URL}/v1/investigations?limit=100${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`,
      Object.assign({ tags: { endpoint: 'setup' } }, HEADERS),
    );
    if (page.status !== 200) throw new Error(`case list: ${page.status} ${page.body}`);
    for (const item of page.json('items')) ids.push(item.id);
    cursor = page.json('next_cursor');
    if (!cursor) break;
  }
  if (ids.length === 0) throw new Error('no cases for this tenant');
  return { ids };
}

export default function (data) {
  const id = data.ids[pick(data.ids.length)];
  const res = http.get(
    `${BASE_URL}/v1/investigations/${id}/related`,
    Object.assign({ tags: { endpoint: 'related' } }, HEADERS),
  );
  check(res, { 'related 200': (r) => r.status === 200 });
}
