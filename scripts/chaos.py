"""Chaos drill (M6): inject the FAILURE_MATRIX faults into the running bench stack under
load, then prove nothing was lost or duplicated.

    ./scripts/dev.ps1 bench-up                       # API + publisher + feature-updater + shadow-scorer
    python scripts/chaos.py --api-key <key>          # plain Python 3.10+, no dependencies

Timeline (default 200 RPS for 180 s of k6 hot-path load):
  t+20 s  Redis stopped for 20 s        F4   velocity -> Postgres, rate limiter fails open
  t+60 s  outbox-publisher SIGKILLed    F5/F6 backlog grows, re-publishes on restart
  t+95 s  feature-updater SIGKILLed     F7   uncommitted offsets are redelivered
  t+112 s shadow-scorer SIGKILLed       F14  same, for the M12 shadow scorer
  t+130 s app DB connections terminated F12  in-flight requests 503, pool reconnects
  t+150 s a 2 s DB stall (table lock)   F4d  requests behind it wait or fail fast
Then: wait for the backlog to drain, replay anything dead-lettered, and run
`apps.worker reconcile --strict` (every published outbox event in each consumer's inbox), and
check that every payment decided during the drill has exactly one score from the shadow
model (F14; the primary key forbids two). Exit code 0 only if both hold.
The k6 summary (p50 / p93 / p97 / p99, error count) lands in load/results/chaos-latest.json.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKER = ["/opt/venv/bin/python", "-m", "apps.worker"]
START = time.monotonic()


def say(msg: str) -> None:
    print(f"[t+{time.monotonic() - START:6.1f}s] {msg}", flush=True)


def compose(*args: str, check: bool = True, capture: bool = False) -> str:
    result = subprocess.run(
        ["docker", "compose", "--profile", "bench", *args],
        cwd=ROOT,
        check=check,
        text=True,
        stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
        stderr=subprocess.STDOUT if capture else subprocess.DEVNULL,
    )
    return result.stdout or ""


def psql(sql: str) -> str:
    return compose(
        "exec", "-T", "postgres", "sh", "-c",
        f'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "{sql}"',
        capture=True,
    ).strip()


def redis_outage() -> None:
    compose("stop", "redis")
    say("F4   redis stopped")
    time.sleep(20)
    compose("start", "redis")
    say("F4   redis started")


def kill_and_restart(service: str, label: str, down_s: float) -> Callable[[], None]:
    def drill() -> None:
        compose("kill", "-s", "SIGKILL", service)
        say(f"{label} {service} SIGKILLed")
        time.sleep(down_s)
        compose("start", service)
        say(f"{label} {service} restarted")

    return drill


def kill_db_connections() -> None:
    killed = psql(
        "SELECT count(pg_terminate_backend(pid)) FROM pg_stat_activity "
        "WHERE usename = 'ledgerguard_app'"
    )
    say(f"F12  terminated {killed} app connections")


def db_stall() -> None:
    psql("BEGIN; LOCK TABLE outbox_events IN ACCESS EXCLUSIVE MODE; SELECT pg_sleep(2); COMMIT;")
    say("F4d  2 s lock on outbox_events released")


def dlq_size() -> int:
    """Messages ever written to the DLQ (the topic keeps old runs' messages)."""
    out = compose("run", "--rm", "--no-deps", "feature-updater", *WORKER, "reconcile",
                  check=False, capture=True)
    for line in out.splitlines():
        if line.startswith("dead-lettered:"):
            return int(line.split(":")[1])
    raise RuntimeError("reconcile output had no dead-lettered line:\n" + out)


def shadow_gaps(since: str) -> tuple[str, int]:
    """(shadow version, engine decisions since ``since`` with no score from it)."""
    version = psql("SELECT model_version FROM model_registry WHERE shadow")
    if not version:
        return "", 0
    missing = psql(
        "SELECT count(*) FROM risk_decisions d WHERE d.created_at >= '" + since + "' "
        "AND d.policy_version NOT LIKE '%+analyst_override' AND NOT EXISTS (SELECT 1 FROM "
        "shadow_scores s WHERE s.risk_decision_id = d.id AND s.model_version = '" + version + "')"
    )
    return version, int(missing or 0)


def outbox_backlog() -> int:
    return int(psql("SELECT count(*) FROM outbox_events WHERE published_at IS NULL") or 0)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api-key", required=True)
    parser.add_argument("--rate", default="200")
    parser.add_argument("--duration-s", type=int, default=180)
    args = parser.parse_args()

    env = os.environ | {
        "LOAD_API_KEY": args.api_key,
        "LOAD_RATE": args.rate,
        "LOAD_DURATION": f"{args.duration_s}s",
    }
    dlq_before = dlq_size()
    drill_start = psql("SELECT now()")
    say(f"k6 hot path: {args.rate} RPS for {args.duration_s} s (DLQ holds {dlq_before} old)")
    k6 = subprocess.Popen(
        ["docker", "compose", "--profile", "bench", "run", "--rm", "--no-deps", "k6", "run",
         "--summary-export", "/load/results/chaos-latest.json", "/load/transactions.js"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    timeline: list[tuple[float, Callable[[], None]]] = [
        (20, redis_outage),
        (60, kill_and_restart("outbox-publisher", "F5  ", 15)),
        (95, kill_and_restart("feature-updater", "F7  ", 15)),
        (112, kill_and_restart("shadow-scorer", "F14 ", 15)),
        (130, kill_db_connections),
        (150, db_stall),
    ]
    threads = []
    for at, drill in timeline:
        time.sleep(max(0.0, at - (time.monotonic() - START)))
        thread = threading.Thread(target=drill)
        thread.start()
        threads.append(thread)
    for thread in threads:
        thread.join()
    k6.wait()
    say(f"k6 finished (exit {k6.returncode}; thresholds may fail by design under chaos)")

    deadline = time.monotonic() + 120
    while (backlog := outbox_backlog()) and time.monotonic() < deadline:
        say(f"waiting for outbox backlog: {backlog}")
        time.sleep(5)
    time.sleep(15)  # let consumers finish the tail and commit offsets
    new_dead = dlq_size() - dlq_before
    say(f"dead-lettered during this drill: {new_dead}")
    if new_dead:
        replay = compose("run", "--rm", "--no-deps", "feature-updater", *WORKER, "replay-dlq",
                         "--all", check=False, capture=True)
        say("replay-dlq: " + (replay.strip().splitlines() or ["(nothing)"])[-1])
        time.sleep(10)
    rec = subprocess.run(
        ["docker", "compose", "--profile", "bench", "run", "--rm", "--no-deps", "feature-updater",
         *WORKER, "reconcile", "--strict"],
        cwd=ROOT, text=True, capture_output=True,
    )
    print(rec.stdout.strip())

    summary = json.loads((ROOT / "load" / "results" / "chaos-latest.json").read_text())
    dur = summary["metrics"]["http_req_duration"]
    failed = summary["metrics"]["http_req_failed"]
    say(
        "k6: p50 {med:.1f} / p93 {p93:.1f} / p97 {p97:.1f} / p99 {p99:.1f} ms; "
        "failed {fails} of {total}".format(
            med=dur["med"], p93=dur["p(93)"], p97=dur["p(97)"], p99=dur["p(99)"],
            fails=failed["passes"], total=failed["passes"] + failed["fails"],
        )
    )
    shadow, gaps = shadow_gaps(drill_start)
    if shadow:
        say(f"F14  decisions during the drill without a {shadow} shadow score: {gaps}")
    else:
        say("F14  no shadow model registered: shadow check skipped")
    ok = rec.returncode == 0 and gaps == 0
    say("RECONCILED" if ok else "NOT RECONCILED")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
