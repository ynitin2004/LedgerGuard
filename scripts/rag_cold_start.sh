#!/usr/bin/env bash
# Cold start of the internal retrieval service (M8.1, ADR-044): remove the container,
# start it, and time until compose reports it healthy (/readyz answers). Repeats N times
# and writes JSON. "to_healthy" includes container start and the 2 s healthcheck
# interval, so it is an upper bound; "startup_ms" is the service's own start-up: models, index and one warm-up search.
#   scripts/rag_cold_start.sh [runs] [out.json]
set -euo pipefail
runs=${1:-3}
out=${2:-backend/evals/results/m81-service-cold-start-linux.json}
rows=()
for i in $(seq 1 "$runs"); do
  docker compose --profile rag rm -sf rag >/dev/null 2>&1
  start=$(date +%s%3N)
  docker compose --profile rag up -d --wait rag >/dev/null 2>&1
  end=$(date +%s%3N)
  load=$(docker compose --profile rag logs rag 2>/dev/null | grep -o '"startup_ms": [0-9.]*' | tail -1 | awk '{print $2}')
  echo "run $i: to_healthy $((end - start)) ms, startup_ms ${load}"
  rows+=("{\"to_healthy_ms\": $((end - start)), \"startup_ms\": ${load}}")
done
printf '{"date": "%s", "runs": [%s]}\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$(IFS=,; echo "${rows[*]}")" > "$out"
echo "wrote $out"
