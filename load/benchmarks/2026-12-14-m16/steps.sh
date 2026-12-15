#!/usr/bin/env bash
# usage: LOAD_API_KEY=<key> LOAD_CUSTOMERS=40000 ./steps.sh
# M16 breaking point (ADR-054 section 5): one warm-up at 200 RPS, then 60 s steps from
# 200 RPS up by 100 until a step breaks: p99 >= 100 ms, failed requests >= 0.1 %, or any
# dropped iteration. Each step is one ./run.sh run (k6 summary + Postgres and stage data).
set -u
SP="$(cd "$(dirname "$0")" && pwd)"
broken() {  # exit 0 if the k6 summary of $1 breaks the rule
  python - "$SP/../../results/$1.json" <<'PY'
import json, sys
m = json.load(open(sys.argv[1]))["metrics"]
p99 = m["http_req_duration"]["p(99)"]
failed = m["http_req_failed"]["value"]
dropped = m.get("dropped_iterations", {}).get("count", 0)
print(f"rule: p99 {p99:.1f} ms, failed {failed:.4%}, dropped {dropped}")
sys.exit(0 if p99 >= 100 or failed >= 0.001 or dropped > 0 else 1)
PY
}
LOAD_RATE=200 "$SP/run.sh" step_warm
for rate in $(seq 200 100 2000); do
  LOAD_RATE=$rate "$SP/run.sh" "step$rate"
  if broken "step$rate"; then echo "BROKE at $rate RPS"; exit 0; fi
done
echo "no break up to 2000 RPS"
