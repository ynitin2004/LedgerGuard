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


def _summary(path: Path, p99: float, failed: int = 0, dropped: int = 0) -> Path:
    path.write_text(
        json.dumps(
            {
                "metrics": {
                    "http_reqs": {"count": 12000},
                    "http_req_failed": {"passes": failed},
                    "dropped_iterations": {"count": dropped},
                    "http_req_duration": {
                        "med": 12.0,
                        "p(93)": 20.0,
                        "p(97)": 30.0,
                        "p(99)": p99,
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    return path


def test_same_session_rule(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """M16 (ADR-054): the candidate is judged against baseline runs of the same session."""

    def runs(prefix: str, *p99s: float, failed: int = 0, dropped: int = 0) -> list[str]:
        return [
            str(_summary(tmp_path / f"{prefix}{i}.json", p, failed if i == 0 else 0, dropped))
            for i, p in enumerate(p99s)
        ]

    def compare(base: list[str], cand: list[str]) -> int:
        code: int = br.main(["compare", "--baseline", *base, "--candidate", *cand])
        return code

    slow_session = runs("b", 70.0, 80.0, 75.0)  # a session where everything is slower
    # The same code in the same session passes, although 76 ms would fail the fixed file.
    assert compare(slow_session, runs("same", 72.0, 76.0, 81.0)) == 0
    # 25 % above this session's median (75 ms -> limit 93.75 ms) is a regression.
    assert compare(slow_session, runs("slow", 95.0, 94.0, 99.0)) == 1
    assert "more than 25% above the baseline" in capsys.readouterr().out
    # The 100 ms target still applies, whatever the baseline was.
    assert compare(runs("hb", 95.0, 96.0, 97.0), runs("hc", 101.0, 102.0, 99.0)) == 1
    # One failed request or dropped iteration in the candidate fails it.
    assert compare(slow_session, runs("f", 70.0, 70.0, 70.0, failed=1)) == 1
    assert compare(slow_session, runs("d", 70.0, 70.0, 70.0, dropped=3)) == 1
    # A broken baseline run means the session proves nothing: bad input, not a regression.
    assert compare(runs("bb", 70.0, 70.0, 70.0, failed=2), runs("ok", 70.0, 70.0, 70.0)) == 2
    assert "INVALID SESSION" in capsys.readouterr().err
    assert compare(slow_session[:2], runs("two", 70.0, 70.0, 70.0)) == 2
