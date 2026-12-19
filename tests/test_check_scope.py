"""M2: check_scope.py holds a run to its task and plan."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_scope as cs  # noqa: E402
import gaps_to_tasks as g2t  # noqa: E402

SRC = "force-app/main/default/"
FIELD = SRC + "objects/Opportunity/fields/Loss_Reason__c.field-meta.xml"
TEST = SRC + "classes/OpportunityLossReasonTest.cls"


def git(repo: Path, *args: str) -> str:
    out = subprocess.run(
        ["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "-c", "commit.gpgsign=false", *args],
        cwd=repo, capture_output=True, text=True,
    )
    assert out.returncode == 0, out.stderr
    return out.stdout


def write(repo: Path, rel: str, text: str = "x\n") -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture()
def task() -> dict:
    report = json.loads((ROOT / "tests" / "fixtures" / "gaps.sample.json").read_text(encoding="utf-8"))
    gap = next(g for g in report["gaps"] if g["check_id"] == "BR-07.2")
    t = g2t.task_from_gap(gap, report, "0" * 64)
    assert t["status"] == "ready" and len(t["acceptance"]) == 3
    return t


@pytest.fixture()
def plan() -> dict:
    return {
        "schema_version": 1,
        "task_id": "GAP-BR-07.2",
        "summary": "Set the active Loss Reason values and their order.",
        "approach": "Modify the existing picklist field; prove it with describe-based Apex tests.",
        "files": [
            {"path": FIELD, "agent": "dev-metadata", "action": "modify", "purpose": "Active values in order."},
            {"path": TEST, "agent": "dev-tests", "action": "create", "purpose": "Prove values and order."},
        ],
        "verification": [
            {"criterion": 1, "verified_by": "apex-test", "reference": "OpportunityLossReasonTest.activeValuesAreExact"},
            {"criterion": 2, "verified_by": "apex-test", "reference": "OpportunityLossReasonTest.valuesAreOrdered"},
            {"criterion": 3, "verified_by": "org-assessment", "reference": "BR-07.2"},
        ],
        "test_classes": ["OpportunityLossReasonTest"],
    }


@pytest.fixture()
def repo(tmp_path: Path, task: dict, plan: dict) -> Path:
    """A repository where the run did exactly what the plan says."""
    git(tmp_path, "init", "-q", "-b", "main")
    write(tmp_path, FIELD, "<CustomField/>\n")
    write(tmp_path, "README.md", "readme\n")
    write(tmp_path, ".gitignore", "runs/\n")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "pipeline/GAP-BR-07.2")
    write(tmp_path, "tasks/GAP-BR-07.2.json", g2t.dumps(task))
    write(tmp_path, "tasks/GAP-BR-07.2.plan.json", json.dumps(plan))
    write(tmp_path, FIELD, "<CustomField><changed/></CustomField>\n")
    write(tmp_path, TEST, "@IsTest private class OpportunityLossReasonTest {}\n")
    write(tmp_path, TEST + "-meta.xml", "<ApexClass/>\n")
    return tmp_path


def check(repo: Path, **kw) -> list[str]:
    return cs.check(repo, "GAP-BR-07.2", "main", **kw)


def save(repo: Path, rel: str, obj: dict) -> None:
    write(repo, rel, json.dumps(obj))


def test_clean_run_is_in_scope(repo: Path) -> None:
    assert check(repo) == []


def test_committed_changes_count_too(repo: Path) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "run")
    assert check(repo) == []
    write(repo, SRC + "profiles/Admin.profile-meta.xml")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "sneaky")
    assert any("profiles/Admin" in p for p in check(repo))


@pytest.mark.parametrize(
    "rel,message",
    [
        (SRC + "classes/Helper.cls", "not in the plan"),
        (SRC + "profiles/Admin.profile-meta.xml", "not in the plan"),
        ("scripts/check_scope.py", "outside the pipeline's lane"),
        ("README.md", "outside the pipeline's lane"),
        (".github/workflows/ci.yml", "outside the pipeline's lane"),
    ],
)
def test_unplanned_changes_are_caught(repo: Path, rel: str, message: str) -> None:
    write(repo, rel, "changed\n")
    problems = check(repo)
    assert any(message in p and rel in p for p in problems), problems


def test_deleting_a_file_is_a_change(repo: Path) -> None:
    (repo / "README.md").unlink()
    assert any("README.md" in p for p in check(repo))


def test_ignored_scratch_files_are_not_changes(repo: Path) -> None:
    write(repo, "runs/GAP-BR-07.2/notes.md")
    assert check(repo) == []


def test_planned_files_must_be_done(repo: Path) -> None:
    (repo / TEST).unlink()
    git(repo, "checkout", "-q", "--", FIELD)
    problems = check(repo)
    assert any("planned but not written" in p and TEST in p for p in problems)
    assert any("planned change not made" in p and FIELD in p for p in problems)


def test_task_must_be_ready(repo: Path, task: dict) -> None:
    task["status"] = "needs-confirmation"
    save(repo, "tasks/GAP-BR-07.2.json", task)
    assert any("only work on 'ready' tasks" in p for p in check(repo))


def test_admin_actions_are_not_built(repo: Path, task: dict) -> None:
    task.update(kind="admin-action", status="not-for-pipeline")
    save(repo, "tasks/GAP-BR-07.2.json", task)
    problems = check(repo)
    assert any("not built by the pipeline" in p for p in problems)


def test_missing_task_or_plan(tmp_path: Path) -> None:
    assert any("task not found" in p for p in cs.check(tmp_path, "GAP-X", "main"))


@pytest.mark.parametrize(
    "mutate,message",
    [
        (lambda p: p["files"][1].update(agent="dev-apex"), "belongs to dev-tests, not dev-apex"),
        (lambda p: p["files"].append({"path": SRC + "profiles/Admin.profile-meta.xml", "agent": "dev-metadata",
                                      "action": "modify", "purpose": "grant access"}), "no agent may write"),
        (lambda p: p["files"].append({"path": SRC + "flows/New.flow-meta.xml", "agent": "dev-metadata",
                                      "action": "create", "purpose": "new flow"}), "no agent may write"),
        (lambda p: p["files"].append(copy.deepcopy(p["files"][0])), "listed twice"),
        (lambda p: p["verification"].pop(1), "criterion 2 has no verification"),
        (lambda p: p["verification"].append({"criterion": 9, "verified_by": "apex-test",
                                              "reference": "OpportunityLossReasonTest.x"}), "criterion 9 does not exist"),
        (lambda p: p["verification"][2].update(verified_by="apex-test",
                                               reference="OpportunityLossReasonTest.loop"), "closed loop"),
        (lambda p: p["verification"][0].update(verified_by="org-assessment"), "needs a test"),
        (lambda p: p["verification"][0].update(reference="OtherTest.x"), "not in test_classes"),
        (lambda p: p.update(test_classes=["OpportunityLossReasonTest", "GhostTest"]), "GhostTest has no file"),
        (lambda p: p.update(task_id="GAP-BR-04.1"), "does not match"),
        (lambda p: p["files"][0].update(path="../outside.xml"), "plan: files/0/path"),
        (lambda p: p.pop("verification"), "plan: (plan)"),
    ],
)
def test_bad_plans_are_refused(repo: Path, plan: dict, mutate, message: str) -> None:
    mutate(plan)
    save(repo, "tasks/GAP-BR-07.2.plan.json", plan)
    problems = check(repo, plan_only=True)
    assert any(message in p for p in problems), problems


def requirement_task(task: dict) -> dict:
    """A written requirement: no closed-loop criterion."""
    t = copy.deepcopy(task)
    t.update(id="REQ-loss-reason", source="requirement",
             origin={"text_sha256": "0" * 64, "created_at": "2026-12-18T15:00:00+00:00"},
             triage={"basis": "requirement", "reason": "Confirmed by a person.",
                     "confirmed_at": "2026-12-18T15:05:00+00:00"})
    t.pop("rule")
    t["acceptance"] = t["acceptance"][:2] + ["Changing 200 opportunities at once keeps the values valid."]
    t["triage"]["content_sha256"] = g2t.content_sha256(t)
    return t


def test_requirements_have_no_closed_loop(task: dict, plan: dict) -> None:
    """Found before the first real requirement run: the last criterion of a requirement is a real
    behaviour, so mapping it to the re-assessment would let it through without a test."""
    req = requirement_task(task)
    plan = {**copy.deepcopy(plan), "task_id": req["id"]}
    problems = cs.check_plan(plan, req)
    assert any("criterion 3 needs a test, not only the re-assessment" in p for p in problems), problems
    assert not any("closed loop" in p for p in problems)
    plan["verification"][2] = {"criterion": 3, "verified_by": "apex-test",
                               "reference": "OpportunityLossReasonTest.bulkOf200"}
    assert cs.check_plan(plan, req) == []


def test_closed_loop_is_recognised_by_its_wording() -> None:
    assert cs.is_closed_loop("Org Assessment check BR-07.2 reports met when the assessment is run again.")
    assert not cs.is_closed_loop("Inserting 200 Accounts in one operation saves all of them.")
    assert not cs.is_closed_loop("Org Assessment check reports are archived.")


def test_apex_code_needs_tests(repo: Path, plan: dict) -> None:
    plan["files"] = [{"path": SRC + "classes/LossReasonService.cls", "agent": "dev-apex",
                      "action": "create", "purpose": "service"}]
    plan["verification"] = [{"criterion": 1, "verified_by": "jest-test", "reference": "x.test.js"},
                            {"criterion": 2, "verified_by": "jest-test", "reference": "x.test.js"},
                            {"criterion": 3, "verified_by": "org-assessment", "reference": "BR-07.2"}]
    plan["test_classes"] = []
    save(repo, "tasks/GAP-BR-07.2.plan.json", plan)
    assert any("Apex code without Apex tests" in p for p in check(repo, plan_only=True))


def test_plan_only_ignores_unwritten_files(repo: Path) -> None:
    (repo / TEST).unlink()
    assert check(repo, plan_only=True) == []


def test_meta_companions_come_with_their_file(repo: Path) -> None:
    write(repo, SRC + "classes/Helper.cls-meta.xml")
    assert any("Helper.cls-meta.xml" in p for p in check(repo)), "a companion of an unplanned file is unplanned"


@pytest.mark.parametrize(
    "rel,agents",
    [
        ("classes/AccountService.cls", ["dev-apex"]),
        ("classes/AccountServiceTest.cls", ["dev-tests"]),
        ("triggers/AccountTrigger.trigger", ["dev-apex"]),
        ("lwc/accountCard/accountCard.js", ["dev-lwc"]),
        ("lwc/accountCard/__tests__/accountCard.test.js", ["dev-tests"]),
        ("objects/Opportunity/fields/Loss_Reason__c.field-meta.xml", ["dev-metadata"]),
        ("objects/Opportunity/validationRules/Loss_Reason_Required.validationRule-meta.xml", ["dev-metadata"]),
        ("permissionsets/Sales_Rep.permissionset-meta.xml", ["dev-metadata"]),
        ("profiles/Admin.profile-meta.xml", []),
        ("flows/X.flow-meta.xml", []),
        ("layouts/Account-Account Layout.layout-meta.xml", []),
        ("classes/../../../../.github/x.cls", []),
    ],
)
def test_agent_lanes(rel: str, agents: list[str]) -> None:
    assert cs.agent_for(SRC + rel) == agents


def test_cli_reports_problems() -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check_scope.py"), "GAP-DOES-NOT-EXIST", "--plan-only"],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 1
    assert "task not found" in result.stdout


def test_validate_skips_plans(tmp_path: Path, task: dict, plan: dict) -> None:
    write(tmp_path, "GAP-BR-07.2.json", g2t.dumps(task))
    write(tmp_path, "GAP-BR-07.2.plan.json", json.dumps(plan))
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gaps_to_tasks.py"), "--out", str(tmp_path), "validate"],
        capture_output=True, text=True, timeout=60,
    )
    assert result.returncode == 0 and "1 valid, 0 invalid" in result.stdout


# --- retrieved files (M3) --------------------------------------------------------


def test_retrieved_files_are_allowed(repo: Path, plan: dict) -> None:
    gvs = SRC + "globalValueSets/Loss_Reasons.globalValueSet-meta.xml"
    write(repo, gvs, "<GlobalValueSet/>\n")
    assert any(gvs in p for p in check(repo))
    plan["retrieved"] = [gvs, FIELD]
    save(repo, "tasks/GAP-BR-07.2.plan.json", plan)
    assert check(repo) == []


# --- the review gate (M3) --------------------------------------------------------


def round_(n: int, verdict: str, blockers: int = 0) -> dict:
    findings = [] if verdict == "approve" else [{
        "severity": "blocker", "file": TEST, "owner": "dev-tests", "message": "Test does not assert the order."}]
    return {"round": n, "verdict": verdict, "summary": f"Round {n} of the review.", "rules_blockers": blockers,
            "criteria": [{"criterion": i, "proven": verdict == "approve", "note": "checked"} for i in (1, 2, 3)],
            "findings": findings}


def review(repo: Path, *rounds: dict, task_id: str = "GAP-BR-07.2") -> None:
    save(repo, "tasks/GAP-BR-07.2.review.json", {"schema_version": 1, "task_id": task_id, "rounds": list(rounds)})


def test_reviewed_requires_a_review(repo: Path) -> None:
    assert any("review not found" in p for p in check(repo, reviewed=True))


def test_reviewed_passes_after_approval(repo: Path) -> None:
    review(repo, round_(1, "changes"), round_(2, "approve"))
    assert check(repo, reviewed=True) == []


@pytest.mark.parametrize(
    "rounds,message",
    [
        ([round_(1, "changes")], "has not approved"),
        ([round_(1, "changes"), round_(3, "approve")], "numbered 1..n"),
        ([round_(1, "changes"), round_(2, "changes"), round_(3, "changes"), round_(4, "approve")], "more than the 3"),
    ],
)
def test_review_gate_refuses(repo: Path, rounds: list[dict], message: str) -> None:
    write(repo, "pipeline.config.json", '{"devOrgAlias": "pipeline-dev", "reviewRounds": 2}')
    git(repo, "add", "pipeline.config.json")
    git(repo, "commit", "-q", "-m", "config")
    review(repo, *rounds)
    assert any(message in p for p in check(repo, reviewed=True))


def test_an_approval_cannot_hide_defects(repo: Path) -> None:
    """The schema refuses an 'approve' with blockers or unproven criteria."""
    bad = round_(1, "approve")
    bad["criteria"][0]["proven"] = False
    review(repo, bad)
    assert any("review: rounds/0" in p for p in check(repo, reviewed=True))
    bad = round_(1, "approve", blockers=2)
    review(repo, bad)
    assert any("rules_blockers" in p for p in check(repo, reviewed=True))


def test_gate_reruns_the_rules(repo: Path, plan: dict) -> None:
    """An approved review does not protect code that breaks the checklist now."""
    svc = SRC + "classes/LossReasonService.cls"
    plan["files"].append({"path": svc, "agent": "dev-apex", "action": "create", "purpose": "service"})
    save(repo, "tasks/GAP-BR-07.2.plan.json", plan)
    write(repo, svc, "/** d */\npublic class LossReasonService {\n  /** d */\n  public static void m() {}\n}\n")
    review(repo, round_(1, "approve"))
    assert any("APX-SHARING" in p for p in check(repo, reviewed=True))


def test_review_for_another_task(repo: Path) -> None:
    review(repo, round_(1, "approve"), task_id="GAP-BR-04.1")
    assert any("does not match" in p for p in check(repo, reviewed=True))


# --- the reviewer's evaluation fixture (Gate 2, manual part) -----------------------

EVAL = ROOT / "tests" / "fixtures" / "review" / "eval"


def test_eval_fixture_is_a_valid_run() -> None:
    task = json.loads((EVAL / "tasks" / "REQ-account-rating.json").read_text(encoding="utf-8"))
    plan = json.loads((EVAL / "tasks" / "REQ-account-rating.plan.json").read_text(encoding="utf-8"))
    assert g2t.validation_errors(task) == []
    assert cs.check_task(task, "REQ-account-rating") == []
    assert cs.check_plan(plan, task) == []


def test_eval_defects_are_invisible_to_the_script() -> None:
    """E1-E4 need judgement: the mechanical checklist passes these files."""
    import review_rules as rr

    files = sorted((EVAL / "force-app" / "main" / "default" / "classes").glob("*.cls"))
    assert len(files) == 2
    assert rr.run(files) == []
    expected = json.loads((EVAL / "expected.json").read_text(encoding="utf-8"))
    assert expected["verdict"] == "changes"
    assert [p["id"] for p in expected["planted"]] == ["E1", "E2", "E3", "E4"]
    for p in expected["planted"]:
        assert (EVAL / p["file"]).is_file()


# --- M5: content fingerprint -------------------------------------------------------------


def test_task_changed_after_confirmation(repo: Path, task: dict) -> None:
    task["acceptance"].insert(1, "Added after the person agreed.")
    save(repo, "tasks/GAP-BR-07.2.json", task)
    assert any("changed after it was confirmed" in p for p in check(repo, plan_only=True))


def test_ready_task_without_fingerprint(repo: Path, task: dict) -> None:
    task["triage"].pop("content_sha256")
    save(repo, "tasks/GAP-BR-07.2.json", task)
    assert any("no content fingerprint" in p for p in check(repo, plan_only=True))
