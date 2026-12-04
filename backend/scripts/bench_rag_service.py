"""Latency of the running retrieval service over HTTP (M8.1, ADR-044).

    docker compose --profile rag up -d --wait rag
    docker compose --profile rag run --rm rag-bench /opt/venv/bin/python \\
        scripts/bench_rag_service.py --url http://rag:8000 --out evals/results/FILE.json

One request at a time (the ADR-044 latency definition), every golden question
``--repeat`` times, after one warm-up request. Reports client-side latency (HTTP included)
and the service's own stage timings, p50/p93/p97/p99. Questions only: no answers are
scored here, so it may run on any golden set.
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml

from ledgerguard.rag.evals import percentile

BACKEND = Path(__file__).resolve().parents[1]


def _summary(samples: list[float]) -> dict[str, float]:
    return {
        "samples": len(samples),
        **{f"p{p}": round(percentile(samples, p), 2) for p in (50, 93, 97, 99)},
        "max": round(max(samples), 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    parser.add_argument("--url", default="http://rag:8000")
    parser.add_argument("--golden", type=Path, default=BACKEND / "evals" / "golden_v1.yaml")
    parser.add_argument("--repeat", type=int, default=10)
    parser.add_argument("--k", type=int, default=6)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()

    with args.golden.open(encoding="utf-8") as fh:
        questions = [q["question"] for q in yaml.safe_load(fh)["questions"]]
    client_ms: list[float] = []
    stages: dict[str, list[float]] = {}
    with httpx.Client(base_url=args.url, timeout=30.0) as http:
        ready = http.get("/readyz").json()
        http.post("/v1/retrieve", json={"query": "warm up", "k": args.k}).raise_for_status()
        for _ in range(args.repeat):
            for question in questions:
                start = time.perf_counter()
                resp = http.post("/v1/retrieve", json={"query": question, "k": args.k})
                client_ms.append((time.perf_counter() - start) * 1000)
                resp.raise_for_status()
                for stage, ms in resp.json()["timings_ms"].items():
                    stages.setdefault(stage, []).append(ms)
    report: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "url": args.url,
        "pipeline": ready.get("pipeline"),
        "golden_set": args.golden.name,
        "questions": len(questions),
        "repeat": args.repeat,
        "client_latency_ms": _summary(client_ms),
        "server_stage_latency_ms": {s: _summary(v) for s, v in stages.items()},
    }
    c = report["client_latency_ms"]
    print(
        f"{report['pipeline']}: {c['samples']} requests, client p50 {c['p50']} p93 {c['p93']} "
        f"p97 {c['p97']} p99 {c['p99']} max {c['max']} ms"
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
