"""Draw judged claims for human review, and score the judge against the human labels
(M8.1, ADR-044 step 7).

    uv run python scripts/sample_claims_for_review.py sample \\
        evals/results/m81-faithfulness-v1-dev.json evals/results/m81-final-faithfulness-v2.json
    # a person fills in the `human` column of evals/human_review/m81-claims.csv (yes / no)
    uv run python scripts/sample_claims_for_review.py score

The sample holds every claim the judge marked unsupported (so we learn whether its
rejections are right) plus random supported ones up to ``--size`` (seeded). The CSV shows
each claim with the text it cites but **not** the judge's verdict, so the reviewer is not
anchored; verdicts are kept in a separate key file. ``score`` reports judge-human agreement.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import random
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from ledgerguard.config import get_settings
from ledgerguard.infrastructure.rag_assets import load_corpus
from ledgerguard.rag.chunking import KIND_LABEL

BACKEND = Path(__file__).resolve().parents[1]
OUT_DIR = BACKEND / "evals" / "human_review"
SHEET = OUT_DIR / "m81-claims.csv"
KEY = OUT_DIR / "m81-claims-judge-key.json"


async def _chunk_texts(ids: set[str]) -> dict[str, str]:
    if not ids:
        return {}
    engine = create_async_engine(get_settings().database_url)
    try:
        async with engine.connect() as conn:
            rows = await conn.execute(
                text(
                    "SELECT chunk_id, text FROM chunks WHERE chunker = 'recursive' "
                    "AND chunk_id = ANY(:ids)"
                ),
                {"ids": sorted(ids)},
            )
            return {cid: body for cid, body in rows.all()}
    finally:
        await engine.dispose()


def sample(reports: list[Path], size: int, seed: int) -> None:
    claims: list[dict[str, Any]] = []
    for path in reports:
        data = json.loads(path.read_text(encoding="utf-8"))
        for arm in data["arms"]:
            for q in arm["per_question"]:
                for i, d in enumerate(q["details"]):
                    claims.append(
                        {
                            "source": f"{path.stem}|{arm['arm']}|{q['question_id']}|{i}",
                            "claim": d["claim"],
                            "cited": d["cited"],
                            "judge": d["supported"],
                        }
                    )
    rejected = [c for c in claims if not c["judge"]]
    accepted = [c for c in claims if c["judge"]]
    rng = random.Random(seed)  # noqa: S311 - reproducible sampling, not security
    picked = rejected + rng.sample(accepted, max(0, size - len(rejected)))
    rng.shuffle(picked)
    docs = {
        d.source_key: f"{KIND_LABEL[d.kind]}: {d.title}. {d.body}" for d in load_corpus(BACKEND)
    }
    chunks = asyncio.run(_chunk_texts({c for p in picked for c in p["cited"] if "#" in c}))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with SHEET.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["n", "claim", "cited_text", "human"])
        for n, p in enumerate(picked, 1):
            cited = "\n---\n".join(
                f"[{c}] {chunks.get(c) or docs.get(c, '(not found)')}" for c in p["cited"]
            )
            w.writerow([n, p["claim"], cited, ""])
    KEY.write_text(
        json.dumps(
            [{"n": n, "source": p["source"], "judge": p["judge"]} for n, p in enumerate(picked, 1)],
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"{len(picked)} claims ({len(rejected)} judged unsupported) -> {SHEET}")


def score() -> None:
    with SHEET.open(encoding="utf-8") as fh:
        human = {int(r["n"]): r["human"].strip().lower() for r in csv.DictReader(fh)}
    key = {k["n"]: k["judge"] for k in json.loads(KEY.read_text(encoding="utf-8"))}
    labelled = {n: h in ("yes", "y", "true", "1") for n, h in human.items() if h}
    if len(labelled) < len(key):
        sys.exit(f"{len(key) - len(labelled)} claim(s) not labelled yet")
    agree = sum(labelled[n] == key[n] for n in key)
    both = {
        (j, h): sum(1 for n in key if key[n] == j and labelled[n] == h)
        for j in (True, False)
        for h in (True, False)
    }
    print(f"judge-human agreement: {agree}/{len(key)} = {agree / len(key):.3f}")
    print(
        f"judge yes / human yes {both[(True, True)]}, judge yes / human no {both[(True, False)]}, "
        f"judge no / human yes {both[(False, True)]}, judge no / human no {both[(False, False)]}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("reports", nargs="+", type=Path)
    s.add_argument("--size", type=int, default=40)
    s.add_argument("--seed", type=int, default=44)
    sub.add_parser("score")
    args = parser.parse_args()
    if args.cmd == "sample":
        sample(args.reports, args.size, args.seed)
    else:
        score()


if __name__ == "__main__":
    main()
