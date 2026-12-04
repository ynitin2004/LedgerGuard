"""Scale-out benchmark (M6, ADR-026/029/030): N API replicas, direct to Postgres or
through PgBouncer, at a fixed arrival rate. Samples Postgres connections every second.

    python scripts/scale_test.py --api-key <key> --replicas 3 --rate 600
    python scripts/scale_test.py --api-key <key> --replicas 3 --rate 600 --pgbouncer

Needs the bench image (./scripts/dev.ps1 bench-up builds it). Prints one line with
p50 / p93 / p97 / p99, errors, and the peak number of Postgres connections; the k6
summary is saved as load/results/scale-<replicas>x-<rate>-<direct|pgbouncer>.json.
Plain Python 3.10+, no dependencies.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ["-f", "docker-compose.yml", "-f", "infra/bench/scale.yml", "--profile", "bench"]


def compose(env: dict[str, str], *args: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["docker", "compose", *FILES, *args], cwd=ROOT, env=env, check=True, text=True,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.STDOUT if capture else subprocess.DEVNULL,
    )
    return result.stdout or ""


def server_connections(env: dict[str, str]) -> tuple[int, int]:
    """(app-role connections, all client connections) as Postgres sees them."""
    out = compose(
        env, "exec", "-T", "postgres", "sh", "-c",
        'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "SELECT '
        "count(*) FILTER (WHERE usename = 'ledgerguard_app'), count(*) "
        "FROM pg_stat_activity WHERE backend_type = 'client backend'\"",
        capture=True,
    )
    app, total = out.strip().split("|")
    return int(app), int(total)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--replicas", type=int, default=3)
    parser.add_argument("--rate", default="600")
    parser.add_argument("--duration", default="60s")
    parser.add_argument("--pgbouncer", action="store_true")
    args = parser.parse_args()

    mode = "pgbouncer" if args.pgbouncer else "direct"
    env = os.environ | {
        "APP_DB_HOST": "pgbouncer" if args.pgbouncer else "postgres",
        "LOAD_API_KEY": args.api_key,
        "LOAD_RATE": args.rate,
        "LOAD_DURATION": args.duration,
        "LOAD_BASE_URLS": ",".join(
            f"http://ledgerguard-api-{i}:8000" for i in range(1, args.replicas + 1)
        ),
    }
    # PgBouncer holds its server connections while idle, so it must not even run during
    # a direct measurement (it would occupy part of max_connections and skew the result).
    if args.pgbouncer:
        compose(env, "up", "-d", "--wait", "--force-recreate", "pgbouncer")
    else:
        compose(env, "stop", "pgbouncer")
    # Recreate every app container so they all use the chosen database route.
    compose(env, "up", "-d", "--no-build", "--wait", "--force-recreate",
            "--scale", f"api={args.replicas}", "api", "outbox-publisher", "feature-updater")
    time.sleep(5)

    peak = {"app": 0, "total": 0}
    done = threading.Event()

    def sample() -> None:
        while not done.is_set():
            try:
                app, total = server_connections(env)
                peak["app"] = max(peak["app"], app)
                peak["total"] = max(peak["total"], total)
            except (subprocess.CalledProcessError, ValueError):
                pass  # e.g. Postgres refusing new connections: the probe itself failed
            done.wait(1.0)

    sampler = threading.Thread(target=sample)
    sampler.start()
    out_name = f"scale-{args.replicas}x-{args.rate}-{mode}.json"
    k6 = subprocess.run(
        ["docker", "compose", *FILES, "run", "--rm", "--no-deps", "k6", "run",
         "--summary-export", f"/load/results/{out_name}", "/load/transactions.js"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
    )
    done.set()
    sampler.join()

    summary = json.loads((ROOT / "load" / "results" / out_name).read_text())
    dur = summary["metrics"]["http_req_duration"]
    failed = summary["metrics"]["http_req_failed"]
    reqs = summary["metrics"]["http_reqs"]
    print(
        f"{args.replicas} replicas x 4 workers, {args.rate} RPS, {mode}: "
        f"p50 {dur['med']:.1f} / p93 {dur['p(93)']:.1f} / p97 {dur['p(97)']:.1f} / "
        f"p99 {dur['p(99)']:.1f} ms; achieved {reqs['rate']:.0f} RPS; "
        f"failed {failed['passes']} of {failed['passes'] + failed['fails']}; "
        f"peak Postgres connections: app {peak['app']}, all clients {peak['total']} "
        f"(k6 exit {k6.returncode})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
