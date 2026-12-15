"""Benchmark regression check: hot-path k6 runs against a baseline (M15; M16 rule).

    # M16 rule (ADR-054): baseline and candidate measured in the SAME session, interleaved
    # (baseline, candidate, three times), each run on a fresh customer pool of one size
    python scripts/bench_regression.py compare \
        --baseline load/benchmarks/<dir>/base{1,2,3}.txt \
        --candidate load/benchmarks/<dir>/cand{1,2,3}.txt

The M15 form below compares with a fixed file. It is kept as a record only: that rule
flagged runs of unchanged code, because p99 moves with the session (history depth, cache
state, maintenance) by more than its 25 % tolerance (ADR-053).

    # once: build the baseline from runs that are already in the repo
    python scripts/bench_regression.py baseline --label "<what these runs were>" \
        --out load/benchmarks/baseline.json load/benchmarks/2026-12-09-m12/iso{1,2,3}.txt
    # each time: 3 or more new runs (load/benchmarks/<date>-<milestone>/run.sh writes them)
    python scripts/bench_regression.py check load/benchmarks/<dir>/run{1,2,3}.txt

Inputs are k6 end-of-test text summaries (what ``run.sh`` keeps) or ``--summary-export``
JSON files. Plain Python 3.10+, no dependencies; it runs locally, because CI has no stack
to put load on.

The rule, fixed before any run was measured (agreed 2026-12-10):
  - FAIL if any run has a failed request or a dropped iteration;
  - FAIL if the median p99 across the runs is more than 25 % above the baseline's median
    p99, or above the 100 ms plan target.
``compare`` applies the same two tests to the candidate, with the same-session baseline
median in place of the file's; a failed request or dropped iteration in a *baseline* run
makes the session invalid (exit 2), not a regression.
p50, p93 and p97 are reported next to it (the standing rule) but do not decide. A single
run is noisy (the baseline's own runs range 37.9-71.8 ms p99), hence the median of at
least 3. Exit code 0 = PASS, 1 = FAIL, 2 = bad input.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASELINE = ROOT / "load" / "benchmarks" / "baseline.json"
TOLERANCE = 0.25
TARGET_P99_MS = 100.0
MIN_RUNS = 3
PERCENTILES = ("p50", "p93", "p97", "p99")


@dataclass(frozen=True)
class Run:
    name: str
    requests: int
    failed: int
    dropped: int
    p50: float
    p93: float
    p97: float
    p99: float


def _ms(value: str) -> float:
    """k6 prints durations as 812µs, 12.31ms, 1.2s or 1m3s."""
    total = 0.0
    for number, unit in re.findall(r"([\d.]+)(µs|us|ms|s|m)", value):
        total += float(number) * {"µs": 0.001, "us": 0.001, "ms": 1.0, "s": 1000.0, "m": 60000.0}[unit]
    return total


def _from_text(path: Path) -> Run:
    text = path.read_text(encoding="utf-8", errors="replace")
    line = re.search(r"^\s*http_req_duration\.*:\s*(.+)$", text, re.MULTILINE)
    if line is None:
        raise ValueError(f"{path}: no http_req_duration line (not a k6 summary?)")
    stats = dict(re.findall(r"(med|p\(\d+\))=(\S+)", line.group(1)))
    missing = {"med", "p(93)", "p(97)", "p(99)"} - stats.keys()
    if missing:
        raise ValueError(f"{path}: summary lacks {sorted(missing)} (load/lib.js SUMMARY_STATS)")
    failed = re.search(r"http_req_failed\.*:\s*[\d.]+%\s+(\d+) out of (\d+)", text)
    reqs = re.search(r"^\s*http_reqs\.*:\s*(\d+)", text, re.MULTILINE)
    dropped = re.search(r"^\s*dropped_iterations\.*:\s*(\d+)", text, re.MULTILINE)
    if failed is None or reqs is None:
        raise ValueError(f"{path}: no http_req_failed / http_reqs line")
    return Run(
        path.stem,
        int(reqs.group(1)),
        int(failed.group(1)),
        int(dropped.group(1)) if dropped else 0,
        _ms(stats["med"]),
        _ms(stats["p(93)"]),
        _ms(stats["p(97)"]),
        _ms(stats["p(99)"]),
    )


def _from_json(path: Path) -> Run:
    metrics = json.loads(path.read_text(encoding="utf-8"))["metrics"]
    dur = metrics["http_req_duration"]
    failed = metrics["http_req_failed"]
    return Run(
        path.stem,
        int(metrics["http_reqs"]["count"]),
        int(failed["passes"]),  # k6 counts a failed request as a "pass" of the rate
        int(metrics.get("dropped_iterations", {}).get("count", 0)),
        float(dur["med"]),
        float(dur["p(93)"]),
        float(dur["p(97)"]),
        float(dur["p(99)"]),
    )


def load_run(path: Path) -> Run:
    return _from_json(path) if path.suffix == ".json" else _from_text(path)


def median_of(runs: list[Run]) -> dict[str, float]:
    return {p: round(statistics.median(getattr(r, p) for r in runs), 2) for p in PERCENTILES}


def table(runs: list[Run], baseline: dict[str, float] | None) -> str:
    head = f"{'run':<14}{'requests':>9}{'failed':>8}{'dropped':>8}" + "".join(
        f"{p + ' ms':>10}" for p in PERCENTILES
    )
    lines = [head, "-" * len(head)]
    for r in runs:
        lines.append(
            f"{r.name:<14}{r.requests:>9}{r.failed:>8}{r.dropped:>8}"
            + "".join(f"{getattr(r, p):>10.1f}" for p in PERCENTILES)
        )
    med = median_of(runs)
    lines.append(f"{'median':<14}{'':>25}" + "".join(f"{med[p]:>10.1f}" for p in PERCENTILES))
    if baseline:
        lines.append(
            f"{'baseline':<14}{'':>25}" + "".join(f"{baseline[p]:>10.1f}" for p in PERCENTILES)
        )
    return "\n".join(lines)


def verdict(runs: list[Run], base: dict[str, float]) -> list[str]:
    """Reasons to fail; empty = pass."""
    reasons = []
    for r in runs:
        if r.failed or r.dropped:
            reasons.append(f"{r.name}: {r.failed} failed requests, {r.dropped} dropped iterations")
    p99 = median_of(runs)["p99"]
    limit = base["p99"] * (1 + TOLERANCE)
    if p99 > limit:
        reasons.append(
            f"median p99 {p99:.1f} ms is more than {TOLERANCE:.0%} above the baseline "
            f"{base['p99']:.1f} ms (limit {limit:.1f} ms)"
        )
    if p99 > TARGET_P99_MS:
        reasons.append(f"median p99 {p99:.1f} ms is above the {TARGET_P99_MS:.0f} ms target")
    return reasons


def _compare(base_runs: list[Run], runs: list[Run]) -> int:
    if len(base_runs) < MIN_RUNS or len(runs) < MIN_RUNS:
        print(f"bad input: need at least {MIN_RUNS} runs on each side", file=sys.stderr)
        return 2
    print("baseline (same session)")
    print(table(base_runs, None))
    print("candidate")
    base = median_of(base_runs)
    print(table(runs, base))
    broken = [r.name for r in base_runs if r.failed or r.dropped]
    if broken:
        print(
            f"INVALID SESSION: baseline runs with failed requests or dropped iterations: "
            f"{', '.join(broken)}",
            file=sys.stderr,
        )
        return 2
    reasons = verdict(runs, base)
    for reason in reasons:
        print(f"FAIL: {reason}")
    print("PASS" if not reasons else "REGRESSION")
    return 0 if not reasons else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("baseline", help="write a baseline file from existing runs")
    b.add_argument("--label", required=True, help="what these runs were (kept in the file)")
    b.add_argument("--out", type=Path, default=DEFAULT_BASELINE)
    b.add_argument("runs", nargs="+", type=Path)
    c = sub.add_parser("check", help="compare new runs with the fixed baseline file (M15)")
    c.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    c.add_argument("runs", nargs="+", type=Path)
    s = sub.add_parser("compare", help="candidate against a baseline of the same session (M16)")
    s.add_argument("--baseline", nargs="+", type=Path, required=True)
    s.add_argument("--candidate", nargs="+", type=Path, required=True)
    args = parser.parse_args(argv)

    try:
        if args.cmd == "compare":
            base_runs = [load_run(p) for p in args.baseline]
            runs = [load_run(p) for p in args.candidate]
        else:
            runs = [load_run(p) for p in args.runs]
    except (OSError, ValueError, KeyError) as exc:
        print(f"bad input: {exc}", file=sys.stderr)
        return 2
    if args.cmd == "compare":
        return _compare(base_runs, runs)
    if len(runs) < MIN_RUNS:
        print(f"bad input: need at least {MIN_RUNS} runs, got {len(runs)}", file=sys.stderr)
        return 2

    if args.cmd == "baseline":
        body = {
            "label": args.label,
            "runs": [asdict(r) | {"file": str(p.as_posix())} for r, p in zip(runs, args.runs)],
            "median": median_of(runs),
            "rule": {"tolerance": TOLERANCE, "target_p99_ms": TARGET_P99_MS, "min_runs": MIN_RUNS},
        }
        args.out.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
        print(table(runs, None))
        print(f"wrote {args.out}")
        return 0

    base_file = json.loads(args.baseline.read_text(encoding="utf-8"))
    base = base_file["median"]
    print(f"baseline: {base_file['label']}")
    print(table(runs, base))
    reasons = verdict(runs, base)
    for reason in reasons:
        print(f"FAIL: {reason}")
    print("PASS" if not reasons else "REGRESSION")
    return 0 if not reasons else 1


if __name__ == "__main__":
    sys.exit(main())
