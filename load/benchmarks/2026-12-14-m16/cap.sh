#!/usr/bin/env bash
# usage: LOAD_API_KEY=<key> LOAD_CUSTOMERS=40000 ./cap.sh
# M16 cap on case opening (ADR-054 section 5): the investigator runs on the same host (mock
# LLM, no CPU cap). One uncapped warm-up, then uncapped and capped runs interleaved, three
# each, 200 RPS / 60 s. Before each run the investigator is restarted in that mode and its
# backlog drained to 0, so no run inherits the previous one's backlog; the backlog right
# after each run is recorded.
set -u
SP="$(cd "$(dirname "$0")" && pwd)"
cd "$SP/../../.."
CAP=${CAP:-20}
lag() { docker exec ledgerguard-redpanda-1 rpk group describe investigator 2>/dev/null | awk '/TOTAL-LAG/ {print $2}'; }
mode() {  # $1 = cases per second (0 = uncapped); restart the investigator, drain the backlog
  LG_INVESTIGATOR_MAX_CASES_PER_S=$1 docker compose --profile bench up -d --no-build --force-recreate investigator >/dev/null 2>&1
  for _ in $(seq 1 180); do
    sleep 5
    [ "$(lag)" = "0" ] && return 0
  done
  echo "backlog did not drain: $(lag)"
}
run() {  # $1 label, $2 cap
  mode "$2"
  echo "== $1 start lag=$(lag) cap=$2"
  LG_INVESTIGATOR_MAX_CASES_PER_S=$2 LOAD_RATE=200 "$SP/run.sh" "$1"
  echo "after $1: lag=$(lag)" | tee -a "$SP/$1.txt"
}
run cap_warm 0
for i in 1 2 3; do
  run "uncapped$i" 0
  run "capped$i" "$CAP"
done
mode 0
echo "drained after the set: lag=$(lag)"
