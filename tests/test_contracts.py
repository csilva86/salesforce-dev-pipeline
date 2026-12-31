"""The pipeline as an engine of salesforce-delivery: the gaps.json it reads."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures"
SCHEMA = json.loads((ROOT / "contracts" / "gaps.schema.json").read_text(encoding="utf-8"))


def errors(data) -> list[str]:
    return [e.message for e in Draft202012Validator(SCHEMA).iter_errors(data)]


def test_the_gaps_org_assessment_writes_follow_the_product_contract():
    # gaps.sample.json is older and hand-made (some gaps have no recommendation); this fixture is real output.
    assert errors(json.loads((FIXTURES / "delivery-gaps.json").read_text(encoding="utf-8"))) == []


def test_tasks_from_the_gaps_org_assessment_v1_writes(tmp_path):
    """delivery-gaps.json was written by Org Assessment v1.0.0 for the product's fictitious example."""
    res = subprocess.run([sys.executable, str(ROOT / "scripts" / "gaps_to_tasks.py"), "--out", str(tmp_path),
                          "from-gaps", str(FIXTURES / "delivery-gaps.json")],
                         capture_output=True, text=True, encoding="utf-8")
    assert res.returncode == 0, res.stderr
    tasks = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(tmp_path.glob("GAP-*.json"))]
    gaps = json.loads((FIXTURES / "delivery-gaps.json").read_text(encoding="utf-8"))["gaps"]
    assert sorted(t["id"] for t in tasks) == sorted(f"GAP-{g['check_id']}" for g in gaps)
    check = subprocess.run([sys.executable, str(ROOT / "scripts" / "gaps_to_tasks.py"), "--out", str(tmp_path),
                            "validate"], capture_output=True, text=True, encoding="utf-8")
    assert check.returncode == 0, check.stdout + check.stderr
