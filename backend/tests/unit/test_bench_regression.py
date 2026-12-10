"""M15 benchmark regression check (``scripts/bench_regression.py``) on the committed M12
k6 summaries: parsing, the fixed rule, and its exit codes."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[3]
M12 = ROOT / "load" / "benchmarks" / "2026-12-09-m12"


def _script() -> Any:
    spec = importlib.util.spec_from_file_location(
        "bench_regression", ROOT / "scripts" / "bench_regression.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look their module up
    spec.loader.exec_module(module)
    return module


br = _script()


def test_reads_the_k6_text_summary() -> None:
    run = br.load_run(M12 / "iso1.txt")
    assert (run.requests, run.failed, run.dropped) == (12002, 0, 0)
    assert (run.p50, run.p93, run.p97, run.p99) == (12.31, 21.96, 36.75, 71.81)
    assert br.load_run(M12 / "back1.txt").dropped == 302


def test_reads_k6_durations_in_any_unit() -> None:
    assert br._ms("812µs") == pytest.approx(0.812)
    assert br._ms("1.2s") == pytest.approx(1200)
    assert br._ms("1m3s") == pytest.approx(63000)


def test_the_committed_baseline_is_what_the_script_builds(tmp_path: Path) -> None:
    out = tmp_path / "b.json"
    committed = json.loads((ROOT / "load" / "benchmarks" / "baseline.json").read_text("utf-8"))
    runs = [ROOT / r["file"] for r in committed["runs"]]
    assert (
        br.main(["baseline", "--label", committed["label"], "--out", str(out), *map(str, runs)])
        == 0
    )
    assert json.loads(out.read_text("utf-8"))["median"] == committed["median"]


def test_the_rule(capsys: pytest.CaptureFixture[str]) -> None:
    def check(*names: str) -> int:
        code: int = br.main(["check", *(str(M12 / n) for n in names)])
        return code

    assert check("iso1.txt", "iso2.txt", "iso3.txt") == 0
    assert check("iso4.txt", "iso5.txt", "dev1.txt") == 1  # median p99 74.5 > 1.25 x 45.9
    assert "more than 25% above" in capsys.readouterr().out
    assert check("back1.txt", "back2.txt", "back3.txt") == 1
    out = capsys.readouterr().out
    assert "dropped iterations" in out
    assert "above the 100 ms target" in out
    assert check("iso1.txt", "iso2.txt") == 2  # fewer than 3 runs
