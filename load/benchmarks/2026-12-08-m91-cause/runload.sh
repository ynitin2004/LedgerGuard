#!/usr/bin/env bash
# usage: runload.sh <label>  -> one k6 200 RPS/60 s run + Postgres deltas during it
set -u
# usage: LOAD_API_KEY=<key> ./runload.sh <label>  (writes <label>.log next to this script)
SP="$(cd "$(dirname "$0")" && pwd)"
cd "$SP/../../.."
LBL=$1
snap() { docker exec -i ledgerguard-postgres-1 sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -F " "' <<'SQL'
select b.buffers_backend, b.buffers_clean, b.buffers_checkpoint, b.checkpoints_timed + b.checkpoints_req,
       (select sum(heap_blks_read) + sum(idx_blks_read) from pg_statio_user_tables),
       w.wal_fpi, w.wal_bytes
from pg_stat_bgwriter b, pg_stat_wal w;
SQL
}
S0=$(snap)
: "${LOAD_API_KEY:?set LOAD_API_KEY}"; export LOAD_API_KEY
MSYS_NO_PATHCONV=1 docker compose --profile bench run --rm --no-deps k6 run --summary-export /load/results/latest.json /load/transactions.js 2>&1 | sed 's/\x1b\[[0-9;]*m//g' > "$SP/$LBL.log"
S1=$(snap)
echo "== $LBL $(date -u +%H:%M:%S)"
grep -E "http_req_duration\.|http_reqs\.|dropped_iterations" "$SP/$LBL.log" | sed 's/  */ /g'
python - "$S0" "$S1" <<'PY'
import sys
a = [int(x) for x in sys.argv[1].split()]; b = [int(x) for x in sys.argv[2].split()]
d = [y - x for x, y in zip(a, b)]
print(f"pg during run: backend_writes={d[0]} bgwriter_clean={d[1]} checkpoint_writes={d[2]} checkpoints={d[3]} "
      f"disk_reads={d[4]} wal_fpi={d[5]} wal_MB={d[6]/1e6:.0f}")
PY
