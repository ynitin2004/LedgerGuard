// Mixed read/write (M6, ADR-028): merchants create payments and read them back, while
// analysts page through the case queue. Reads are what a read replica would take over.
//
// Env: BASE_URL, API_KEY, ANALYST_TOKEN (scripts/mint_dev_jwt.py --role analyst
//      --tenant-id <tenant of the API_KEY client>), WRITE_RATE (default 160),
//      READ_RATE (merchant GETs, default 30), QUEUE_RATE (analyst lists, default 10),
//      DURATION (default 60s).
import http from 'k6/http';
import { check } from 'k6';
import { API_KEY, SUMMARY_STATS, baseUrl, pick, postPayment, requireReady } from './lib.js';

const ANALYST_TOKEN = __ENV.ANALYST_TOKEN;
const DURATION = __ENV.DURATION || '60s';

function rate(name, rps) {
  return {
    executor: 'constant-arrival-rate',
    exec: name,
    rate: rps,
    timeUnit: '1s',
    duration: DURATION,
    preAllocatedVUs: 50,
    maxVUs: 300,
  };
}

export const options = {
  scenarios: {
    writes: rate('writes', parseInt(__ENV.WRITE_RATE || '160', 10)),
    merchant_reads: rate('merchantReads', parseInt(__ENV.READ_RATE || '30', 10)),
    analyst_queue: rate('analystQueue', parseInt(__ENV.QUEUE_RATE || '10', 10)),
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{endpoint:create_transaction}': ['p(99)<100'],
    'http_req_duration{endpoint:get_transaction}': ['p(99)<100'],
    'http_req_duration{endpoint:list_cases}': ['p(99)<250'],
  },
  summaryTrendStats: SUMMARY_STATS,
};

// Ids created by this VU; merchant reads pick from them (no shared state across VUs).
const created = [];

export function setup() {
  requireReady();
  if (!ANALYST_TOKEN) throw new Error('ANALYST_TOKEN is required for the mixed scenario');
}

export function writes() {
  const res = postPayment();
  if (check(res, { 'create 201': (r) => r.status === 201 })) {
    created.push(res.json('id'));
    if (created.length > 500) created.shift();
  }
}

export function merchantReads() {
  if (created.length === 0) {
    // This VU has not written yet: write once so it has something of its own to read.
    const res = postPayment();
    if (res.status === 201) created.push(res.json('id'));
    return;
  }
  const id = created[pick(created.length)];
  const res = http.get(`${baseUrl()}/v1/transactions/${id}`, {
    headers: { 'X-API-Key': API_KEY },
    tags: { endpoint: 'get_transaction' },
  });
  check(res, { 'get 200': (r) => r.status === 200 });
}

export function analystQueue() {
  const res = http.get(`${baseUrl()}/v1/investigations?limit=50`, {
    headers: { Authorization: `Bearer ${ANALYST_TOKEN}` },
    tags: { endpoint: 'list_cases' },
  });
  check(res, { 'queue 200': (r) => r.status === 200 });
}
