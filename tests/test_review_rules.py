"""Gate 2 (mechanical part): the review checklist rejects every planted defect
and accepts clean, idiomatic code."""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import review_rules as rr  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "review"
BAD = sorted((FIX / "bad").iterdir())
GOOD = sorted((FIX / "good").iterdir())


def expected_rule(path: Path) -> str:
    m = re.match(r"//\s*expect:\s*([A-Z-]+)", path.read_text(encoding="utf-8"))
    assert m, f"{path.name}: first line must be `// expect: RULE-ID`"
    return m.group(1)


def test_every_rule_has_a_planted_defect() -> None:
    planted = {expected_rule(p) for p in BAD}
    blockers = {"APX-LOOP-SOQL", "APX-LOOP-DML", "APX-USER-MODE", "APX-SHARING", "APX-HARDCODED-ID",
                "APX-SOQL-INJECTION", "TRG-LOGIC", "TST-NO-ASSERT", "TST-SEEALLDATA"}
    assert blockers <= planted, f"no planted defect for {blockers - planted}"


@pytest.mark.parametrize("path", BAD, ids=lambda p: p.name)
def test_planted_defect_is_rejected(path: Path) -> None:
    findings = rr.review_file(path)
    rules = [f.rule for f in findings if f.severity == "blocker"]
    assert rules == [expected_rule(path)], f"{path.name}: expected exactly {expected_rule(path)}, got {rules}"


@pytest.mark.parametrize("path", GOOD, ids=lambda p: p.name)
def test_clean_code_passes(path: Path) -> None:
    assert rr.review_file(path) == []


def mutate(tmp_path: Path, name: str, old: str, new: str) -> list[str]:
    src = (FIX / "good" / name).read_text(encoding="utf-8")
    assert old in src, f"{old!r} not in {name}"
    p = tmp_path / name
    p.write_text(src.replace(old, new, 1), encoding="utf-8")
    return [f.rule for f in rr.review_file(p)]


@pytest.mark.parametrize(
    "name,old,new,rule",
    [
        ("AccountRatingService.cls", "            WITH USER_MODE\n", "", "APX-USER-MODE"),
        ("AccountRatingService.cls", "Database.update(changed, AccessLevel.USER_MODE);", "update changed;",
         "APX-USER-MODE"),
        ("AccountRatingService.cls", "                changed.add(a);",
         "                Database.update(a, AccessLevel.USER_MODE);", "APX-LOOP-DML"),
        ("AccountRatingService.cls", "public with sharing class", "public class", "APX-SHARING"),
        ("AccountRatingService.cls", "public with sharing class", "public without sharing class", "APX-SHARING"),
        ("AccountTrigger.trigger", "AccountTriggerHandler.handle(",
         "insert new Task(Subject = 'x'); AccountTriggerHandler.handle(", "TRG-LOGIC"),
        ("AccountRatingServiceTest.cls", "Assert.areEqual(0, updated, 'no ids, no updates');", "", "TST-NO-ASSERT"),
        ("AccountRatingServiceTest.cls", "i < 200", "i < 20", "TST-NO-BULK"),
        ("LossReasonQuery.cls", "AccessLevel.USER_MODE", "AccessLevel.SYSTEM_MODE", "APX-USER-MODE"),
        ("AccountTriggerHandler.cls", "ids.add(a.Id);",
         "ids.add(a.Id); List<Contact> cs = [SELECT Id FROM Contact WITH USER_MODE];", "APX-LOOP-SOQL"),
        ("AccountRatingService.cls", "'Hot' : 'Cold'", "'Hot' : '0015g00000AbCdE'", "APX-HARDCODED-ID"),
    ],
)
def test_small_regressions_are_caught(tmp_path: Path, name: str, old: str, new: str, rule: str) -> None:
    assert rule in mutate(tmp_path, name, old, new)


@pytest.mark.parametrize(
    "code",
    [
        "// for (Account a : as) { update a; }",
        "/* while (true) { [SELECT Id FROM Account]; } */",
        "String s = 'for (x) { delete y; } [SELECT Id FROM Account]';",
    ],
)
def test_comments_and_strings_are_not_code(tmp_path: Path, code: str) -> None:
    p = tmp_path / "Quiet.cls"
    p.write_text(f"/** d */\npublic with sharing class Quiet {{\n    /** d */\n    public static void m() {{\n        {code}\n    }}\n}}\n",
                 encoding="utf-8")
    assert [f.rule for f in rr.review_file(p)] == []


@pytest.mark.parametrize(
    "value,is_id",
    [("005000000000001AAA", True), ("0015g00000AbCdE", True), ("a0B5j00000Zz9Q1", True),
     ("PermissionsRead", False), ("Closed Lost", False), ("Hot", False), ("123456789012345", False)],
)
def test_record_id_pattern(value: str, is_id: bool) -> None:
    assert bool(rr.SF_ID.match(value)) is is_id


def test_soql_for_loop_header_is_fine(tmp_path: Path) -> None:
    p = tmp_path / "Header.cls"
    p.write_text("/** d */\npublic with sharing class Header {\n  /** d */\n  public static Integer n() {\n"
                 "    Integer c = 0;\n    for (Account a : [SELECT Id FROM Account WITH USER_MODE]) { c++; }\n"
                 "    return c;\n  }\n}\n", encoding="utf-8")
    assert rr.review_file(p) == []


# --- task mode -------------------------------------------------------------------


def make_task_repo(tmp_path: Path, method: str) -> Path:
    classes = tmp_path / "force-app" / "main" / "default" / "classes"
    classes.mkdir(parents=True)
    for name in ("AccountRatingService.cls", "AccountRatingServiceTest.cls"):
        (classes / name).write_text((FIX / "good" / name).read_text(encoding="utf-8"), encoding="utf-8")
    plan = {
        "files": [{"path": "force-app/main/default/classes/AccountRatingService.cls"},
                  {"path": "force-app/main/default/classes/AccountRatingServiceTest.cls"}],
        "verification": [
            {"criterion": 1, "verified_by": "apex-test", "reference": f"AccountRatingServiceTest.{method}"},
            {"criterion": 2, "verified_by": "apex-test", "reference": "MissingTest.x"},
            {"criterion": 3, "verified_by": "org-assessment", "reference": "BR-1"},
        ],
    }
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks" / "GAP-X.plan.json").write_text(json.dumps(plan), encoding="utf-8")
    return tmp_path


def test_task_mode_checks_the_test_map(tmp_path: Path) -> None:
    root = make_task_repo(tmp_path, "bulkOf200")
    files, findings = rr.task_files_and_mapping(root, "GAP-X")
    assert [p.name for p in files] == ["AccountRatingService.cls", "AccountRatingServiceTest.cls"]
    assert [f.message for f in findings] == ["criterion 2: test class MissingTest does not exist"]


def test_task_mode_finds_missing_methods(tmp_path: Path) -> None:
    root = make_task_repo(tmp_path, "doesNotExist")
    _, findings = rr.task_files_and_mapping(root, "GAP-X")
    assert any("AccountRatingServiceTest.doesNotExist does not exist" in f.message for f in findings)


def test_cli_exit_codes_and_json() -> None:
    script = ROOT / "scripts" / "review_rules.py"
    bad = subprocess.run([sys.executable, str(script), "--json", *map(str, BAD)], capture_output=True, text=True)
    assert bad.returncode == 1
    data = json.loads(bad.stdout)
    assert data["blockers"] == len(BAD) and data["files"] == len(BAD)
    good = subprocess.run([sys.executable, str(script), *map(str, GOOD)], capture_output=True, text=True)
    assert good.returncode == 0 and "0 blocker(s)" in good.stdout
    missing = subprocess.run([sys.executable, str(script), "--task", "GAP-NOPE"], capture_output=True, text=True)
    assert missing.returncode == 2


def test_repository_source_passes() -> None:
    """What is committed under force-app/ must pass the checklist (CI runs this)."""
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "review_rules.py")], capture_output=True, text=True)
    assert result.returncode == 0, result.stdout


# --- M5: accepted exceptions --------------------------------------------------------------


def test_exception_accepts_only_its_rule_and_class(tmp_path: Path) -> None:
    src = (FIX / "bad" / "SystemModeDml.cls").read_text(encoding="utf-8")
    p = tmp_path / "SystemModeDml.cls"
    p.write_text(src, encoding="utf-8")
    exc = [{"rule": "APX-USER-MODE", "scope": "SystemModeDml", "reason": "Audit rows for every user."}]
    findings = rr.run([p], exceptions=exc)
    assert [f.severity for f in findings] == ["accepted"]
    assert rr.run([p], exceptions=[{**exc[0], "scope": "OtherClass"}])[0].severity == "blocker"


def test_loops_can_never_be_excepted(tmp_path: Path) -> None:
    p = tmp_path / "LoopDmlService.cls"
    p.write_text((FIX / "bad" / "LoopDmlService.cls").read_text(encoding="utf-8"), encoding="utf-8")
    exc = [{"rule": "APX-LOOP-DML", "scope": "LoopDmlService", "reason": "Please let it through anyway."}]
    assert rr.run([p], exceptions=exc)[0].severity == "blocker"
