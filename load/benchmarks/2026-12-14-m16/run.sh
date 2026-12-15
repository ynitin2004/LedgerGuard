#!/usr/bin/env bash
# usage: LOAD_API_KEY=<key> [LOAD_RATE=R] [LOAD_CUSTOMERS=N] [LOAD_DEVICES=N] [LG_INVESTIGATOR_CPUS=x] [LG_INVESTIGATOR_MAX_CASES_PER_S=x] ./run.sh <label> [script.js]
# Copied from 2026-12-10-m15 (M16): the header line also records the rate and the case-opening cap.
# One k6 run against the bench API (default load/transactions.js, 200 RPS / 60 s), then:
# Postgres counter deltas during the run, and per-stage p50/p99 of decision_stage_duration
# from Prometheus over the run window, and (M15) the decision mix of the run's payments and
# the cases opened meanwhile. Everything goes to <label>.txt next to this script.
set -u
SP="$(cd "$(dirname "$0")" && pwd)"
cd "$SP/../../.."
LBL=$1
JS=${2:-transactions.js}
OUT="$SP/$LBL.txt"
snap() { docker exec -i ledgerguard-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F " "' <<'SQL'
select b.buffers_backend, b.buffers_clean, b.buffers_checkpoint, b.checkpoints_timed + b.checkpoints_req,
       (select sum(heap_blks_read) + sum(idx_blks_read) from pg_statio_user_tables),
       w.wal_fpi, w.wal_bytes
from pg_stat_bgwriter b, pg_stat_wal w;
SQL
}
S0=$(snap)
T0=$(date +%s)
MSYS_NO_PATHCONV=1 docker compose --profile bench run --rm --no-deps k6 run \
  --summary-export "/load/results/$LBL.json" "/load/$JS" 2>&1 | sed 's/\x1b\[[0-9;]*m//g' > "$OUT"
T1=$(date +%s)
S1=$(snap)
sleep 20  # one more Prometheus scrape after the last request
{
  echo "== $LBL $(date -u +%Y-%m-%dT%H:%M:%SZ) commit $(git rev-parse --short HEAD) script $JS customers ${LOAD_CUSTOMERS:-2000} devices ${LOAD_DEVICES:-0} investigator_cpus ${LG_INVESTIGATOR_CPUS:-0} rate ${LOAD_RATE:-200} max_cases_per_s ${LG_INVESTIGATOR_MAX_CASES_PER_S:-0}"
  docker exec -i ledgerguard-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F " "' <<SQL
select 'decisions during run: ' || string_agg(decision || '=' || n, ' ') || ' flagged=' ||
       round(100.0 * sum(n) filter (where decision <> 'approve') / sum(n), 1) || '%'
from (select decision, count(*) n from risk_decisions
      where created_at >= to_timestamp($T0) and created_at < to_timestamp($T1)
        and policy_version not like '%+analyst_override' group by 1) d;
select 'cases opened during run: ' || count(*) from investigation_cases
where created_at >= to_timestamp($T0) and created_at < to_timestamp($T1) + interval '30 seconds';
SQL
  python - "$S0" "$S1" "$T0" "$T1" <<'PY'
import json, sys, urllib.parse, urllib.request
a = [int(x) for x in sys.argv[1].split()]; b = [int(x) for x in sys.argv[2].split()]
d = [y - x for x, y in zip(a, b)]
print(f"pg during run: backend_writes={d[0]} bgwriter_clean={d[1]} checkpoint_writes={d[2]} "
      f"checkpoints={d[3]} reads_outside_shared_buffers={d[4]} wal_fpi={d[5]} wal_MB={d[6]/1e6:.0f}")
t0, t1 = int(sys.argv[3]), int(sys.argv[4])
window = max(t1 - t0, 30)
for q in (0.5, 0.99):
    expr = (f"histogram_quantile({q}, sum by (le, stage) "
            f"(increase(ledgerguard_decision_stage_duration_milliseconds_bucket[{window}s])))")
    url = "http://127.0.0.1:9090/api/v1/query?" + urllib.parse.urlencode({"query": expr, "time": t1 + 15})
    rows = json.load(urllib.request.urlopen(url))["data"]["result"]
    stages = sorted((r["metric"].get("stage", "?"), float(r["value"][1])) for r in rows)
    print(f"stage p{int(q*100)} ms: " + ", ".join(f"{s} {v:.1f}" for s, v in stages if v == v))
PY
} >> "$OUT"
grep -E "^== |^decisions|^cases opened|http_req_duration|endpoint:related \}|http_reqs|dropped_iterations|http_req_failed|pg during|stage p" "$OUT" | sed 's/  */ /g'
