"""M5: the closed loop. A gap built by the pipeline is proven met by a new Org Assessment run."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import close_loop as cl  # noqa: E402
import gaps_to_tasks as g2t  # noqa: E402


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    report = json.loads((ROOT / "tests" / "fixtures" / "gaps.sample.json").read_text(encoding="utf-8"))
    gap = next(g for g in report["gaps"] if g["check_id"] == "BR-04.1")
    task = g2t.task_from_gap(gap, report, "0" * 64)
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "GAP-BR-04.1.json").write_text(g2t.dumps(task), encoding="utf-8")
    (tmp_path / "tasks" / "GAP-BR-04.1.validation.json").write_text('{"status": "passed"}', encoding="utf-8")
    return tmp_path


def results(tmp_path: Path, status: str = "met", project: str = "demo-pipeline",
            when: str = "2026-12-19T10:00:00-03:00", check: str = "BR-04.1") -> Path:
    data = {"project": project, "generated_at": when, "counts": {},
            "results": [{"check_id": "BR-01.1", "status": "met", "summary": "x"},
                        {"check_id": check, "status": status, "summary": "1 of 1 grant read, edit on Account."}]}
    p = tmp_path / "results.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    return p


def test_met_closes_the_gap(repo: Path) -> None:
    record = cl.close(repo, "GAP-BR-04.1", results(repo))
    assert record["status"] == "closed" and record["check_id"] == "BR-04.1"
    saved = json.loads((repo / "tasks" / "GAP-BR-04.1.closed.json").read_text(encoding="utf-8"))
    assert saved == record
    assert "results.json" not in json.dumps(saved), "no paths in the record (G7)"
    assert len(saved["results_sha256"]) == 64


@pytest.mark.parametrize("status", ["not_met", "partial"])
def test_still_open(repo: Path, status: str) -> None:
    assert cl.close(repo, "GAP-BR-04.1", results(repo, status=status))["status"] == "open"


@pytest.mark.parametrize(
    "kwargs,reason",
    [
        ({"project": "other-project"}, "results are for project"),
        ({"when": "2026-12-18T10:05:00-03:00"}, "not newer"),
        ({"when": "2026-12-01T00:00:00+00:00"}, "not newer"),
        ({"check": "BR-99.9"}, "not in the results"),
        ({"status": "error"}, "not a verdict"),
        ({"status": "needs_judgement"}, "not a verdict"),
    ],
)
def test_inconclusive(repo: Path, kwargs: dict, reason: str) -> None:
    record = cl.close(repo, "GAP-BR-04.1", results(repo, **kwargs))
    assert record["status"] == "inconclusive" and reason in record["reason"]


def test_requires_a_validated_run(repo: Path) -> None:
    (repo / "tasks" / "GAP-BR-04.1.validation.json").write_text('{"status": "failed"}', encoding="utf-8")
    with pytest.raises(cl.LoopError, match="never passed validation"):
        cl.close(repo, "GAP-BR-04.1", results(repo))


def test_requirements_have_no_loop(repo: Path) -> None:
    task = json.loads((ROOT / "tests" / "fixtures" / "review" / "eval" / "tasks" / "REQ-account-rating.json")
                      .read_text(encoding="utf-8"))
    (repo / "tasks" / "REQ-account-rating.json").write_text(json.dumps(task), encoding="utf-8")
    with pytest.raises(cl.LoopError, match="written requirement"):
        cl.close(repo, "REQ-account-rating", results(repo))


def test_not_results_json(repo: Path) -> None:
    gaps = ROOT / "tests" / "fixtures" / "gaps.sample.json"
    with pytest.raises(cl.LoopError, match="expected Org Assessment results"):
        cl.close(repo, "GAP-BR-04.1", gaps)


def test_cli_exit_codes(repo: Path) -> None:
    script = ROOT / "scripts" / "close_loop.py"
    out = subprocess.run([sys.executable, str(script), "GAP-NOPE", str(results(repo))], capture_output=True, text=True)
    assert out.returncode == 2 and "task not found" in out.stderr


def test_closed_records_are_not_tasks(repo: Path) -> None:
    cl.close(repo, "GAP-BR-04.1", results(repo))
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "gaps_to_tasks.py"), "--out", str(repo / "tasks"),
                          "validate"], capture_output=True, text=True)
    assert out.returncode == 0 and "1 valid, 0 invalid" in out.stdout
