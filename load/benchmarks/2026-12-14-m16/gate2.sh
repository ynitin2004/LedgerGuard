#!/usr/bin/env bash
# usage: LOAD_API_KEY=<key> LOAD_CUSTOMERS=40000 ./gate2.sh
# M16 promotion gate 2 (ADR-054 section 1, as fixed before the run): realistic profile,
# isolated, 200 RPS / 60 s. One warm-up with v2, then v2 and v3 interleaved three times.
# Each switch goes through scripts/activate_model.py; the run starts after the 5 s swap
# interval has passed twice. After each run the thresholds/model triples of the decisions
# made during it are appended to <label>.txt, so the model that served is on record.
# v2 is active again at the end, until the gate is decided.
set -u
SP="$(cd "$(dirname "$0")" && pwd)"
cd "$SP/../../.."
act() {
  uv run --directory backend python scripts/activate_model.py --version "$1" --operator m16-gate2 2>&1 | tail -1
  sleep 12
}
served() {
  docker exec -i ledgerguard-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F " "' <<SQL
select policy_version, count(*) from risk_decisions
where created_at > now() - interval '$1 seconds' group by 1 order by 2 desc;
SQL
}
run() {  # $1 label, $2 model
  act "$2"
  local t0; t0=$(date +%s)
  LOAD_RATE=200 "$SP/run.sh" "$1"
  echo "served by (decisions during the run):" >> "$SP/$1.txt"
  served "$(( $(date +%s) - t0 ))" >> "$SP/$1.txt"
  tail -2 "$SP/$1.txt"
}
run gate2_warm v2
for i in 1 2 3; do
  run "gate2_v2_$i" v2
  run "gate2_v3_$i" v3
done
act v2
