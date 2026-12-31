"""M4: check-only validation and the pull request text.

The Salesforce CLI is simulated with outputs shaped like the CLI's own types
(@salesforce/source-deploy-retrieve MetadataApiDeployStatus): numbers as
strings, single results as objects instead of lists, and a failed
`deploy validate --json` that carries only the job id."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gaps_to_tasks as g2t  # noqa: E402
import pr_body  # noqa: E402
import validate_run as vr  # noqa: E402

SRC = "force-app/main/default/"
SVC = SRC + "classes/AccountRatingService.cls"
TEST = SRC + "classes/AccountRatingServiceTest.cls"
GOOD = ROOT / "tests" / "fixtures" / "review" / "good"
METHODS = ["richAccountsAreHot", "unknownIdsChangeNothing", "bulkOf200"]


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", "-c", "commit.gpgsign=false",
                    *args], cwd=repo, check=True, capture_output=True)


def write(repo: Path, rel: str, text: str) -> None:
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    """A reviewed run: service + test, approved, ready for validation."""
    git(tmp_path, "init", "-q", "-b", "main")
    write(tmp_path, "pipeline.config.json", '{"devOrgAlias": "pipeline-dev", "minCoveragePerClass": 85, "reviewRounds": 2}')
    write(tmp_path, "README.md", "x\n")
    write(tmp_path, ".gitignore", "runs/\n")  # as in the repository: runs/ (and the org gate) stay local
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "switch", "-q", "-c", "pipeline/REQ-account-rating")

    task = {
        "schema_version": 1, "id": "REQ-account-rating", "source": "requirement",
        "origin": {"text_sha256": "0" * 64, "created_at": "2026-12-18T15:00:00+00:00"},
        "title": "Rate accounts by revenue", "business_rule": "Accounts with 1,000,000 or more revenue are Hot.",
        "area": "automations", "severity": "medium", "kind": "code", "status": "ready",
        "triage": {"basis": "requirement", "reason": "Confirmed by a person.", "confirmed_at": "2026-12-18T15:05:00+00:00"},
        "acceptance": ["Rich accounts are Hot.", "No ids change nothing.", "200 accounts in one transaction.",
                       "Org Assessment check BR-11.1 reports met when the assessment is run again."],
        "evidence": [],
    }
    plan = {
        "schema_version": 1, "task_id": "REQ-account-rating", "summary": "Service that rates accounts in bulk.",
        "approach": "One service class in user mode; tests for each criterion.",
        "files": [{"path": SVC, "agent": "dev-apex", "action": "create", "purpose": "Rating logic."},
                  {"path": TEST, "agent": "dev-tests", "action": "create", "purpose": "Proof."}],
        "verification": [{"criterion": i + 1, "verified_by": "apex-test", "reference": f"AccountRatingServiceTest.{m}"}
                         for i, m in enumerate(METHODS)]
        + [{"criterion": 4, "verified_by": "org-assessment", "reference": "BR-11.1"}],
        "test_classes": ["AccountRatingServiceTest"],
        "risks": ["Ratings set by hand are overwritten."],
    }
    review = {"schema_version": 1, "task_id": "REQ-account-rating", "rounds": [{
        "round": 1, "verdict": "approve", "summary": "Bulk-safe, user mode, every criterion proven.",
        "rules_blockers": 0,
        "criteria": [{"criterion": i, "proven": True, "note": "proven by its test"} for i in (1, 2, 3, 4)],
        "findings": [{"severity": "minor", "file": TEST, "owner": "dev-tests", "message": "Add a System.runAs case."}],
    }]}
    task["triage"]["content_sha256"] = g2t.content_sha256(task)
    write(tmp_path, "tasks/REQ-account-rating.json", g2t.dumps(task))
    write(tmp_path, "tasks/REQ-account-rating.plan.json", json.dumps(plan))
    write(tmp_path, "tasks/REQ-account-rating.review.json", json.dumps(review))
    write(tmp_path, SVC, (GOOD / "AccountRatingService.cls").read_text(encoding="utf-8"))
    write(tmp_path, TEST, (GOOD / "AccountRatingServiceTest.cls").read_text(encoding="utf-8"))
    return tmp_path


def success(job: str = "0Af000000000001", not_covered: str = "1", check_only: bool = True) -> dict:
    return {"status": 0, "result": {
        "id": job, "status": "Succeeded", "success": True, "checkOnly": check_only, "numberTestErrors": 0,
        "details": {"runTestResult": {
            "numTestsRun": "3", "numFailures": "0", "totalTime": "900",
            "successes": [{"id": "01p", "name": "AccountRatingServiceTest", "methodName": m, "time": "10"}
                          for m in METHODS],
            "codeCoverage": {"id": "01p", "name": "AccountRatingService", "type": "Class",
                             "numLocations": "20", "numLocationsNotCovered": not_covered},
        }}}}


FAILED_VALIDATE = {"status": 1, "name": "FailedValidationError", "exitCode": 1,
                   "message": "Failed to validate the deployment (0Af000000000002).",
                   "data": {"deployId": "0Af000000000002"}}

FAILED_REPORT = {"status": 0, "result": {
    "id": "0Af000000000002", "status": "Failed", "success": False, "checkOnly": True,
    "details": {
        "componentFailures": {"fileName": "classes/AccountRatingService.cls", "fullName": "AccountRatingService",
                              "lineNumber": "12", "problem": "Variable does not exist: ratting",
                              "problemType": "Error", "success": "false"},
        "runTestResult": {
            "numTestsRun": "3", "numFailures": "1", "totalTime": "1",
            "failures": {"id": "01p", "name": "AccountRatingServiceTest", "methodName": "bulkOf200",
                         "message": "System.AssertException: Assertion Failed: half of 200 are Hot",
                         "stackTrace": "", "type": "Class", "time": "1", "packageName": "x"},
            "successes": [{"id": "01p", "name": "AccountRatingServiceTest", "methodName": m, "time": "1"}
                          for m in METHODS[:2]],
            "codeCoverage": [{"id": "01p", "name": "AccountRatingService", "type": "Class",
                              "numLocations": "20", "numLocationsNotCovered": "8"}],
        }}}}


def allowed_gate(repo: Path, alias: str) -> None:
    import check_org

    check_org.gate(repo, alias, run=lambda argv, root: {"status": 0, "result": {"records": [
        {"Id": "00D000000000001", "Name": "Dev", "OrganizationType": "Developer Edition", "IsSandbox": False}]}})


@pytest.fixture()
def fake_sf(monkeypatch, repo: Path):
    # A recent allowed org gate for every pipeline org (G8); the gate has its own tests.
    for alias in vr.load_config(repo)["aliases"]:
        allowed_gate(repo, alias)
    calls: list[list[str]] = []
    responses: list[dict] = []

    def run(argv, root):
        vr.guarded(argv, root)  # the real guard still checks every command
        calls.append(argv)
        return responses.pop(0)

    monkeypatch.setattr(vr, "run_sf", run)
    return calls, responses


def test_success_is_recorded(repo: Path, fake_sf) -> None:
    calls, responses = fake_sf
    responses.append(success())
    record = vr.validate(repo, "REQ-account-rating", base="main")
    assert record["status"] == "passed" and record["problems"] == []
    assert [c["result"] for c in record["criteria"]] == ["passed"] * 3
    assert record["coverage"] == [{"name": "AccountRatingService", "percent": 95.0, "floor": 85, "ok": True}]
    saved = json.loads((repo / "tasks" / "REQ-account-rating.validation.json").read_text(encoding="utf-8"))
    assert saved["job_id"] == "0Af000000000001" and saved["target_org"] == "pipeline-dev"

    (cmd,) = calls
    assert cmd[:4] == ["sf", "project", "deploy", "validate"]
    assert cmd[cmd.index("--target-org") + 1] == "pipeline-dev"
    assert cmd[cmd.index("--test-level") + 1] == "RunSpecifiedTests"
    assert cmd[cmd.index("--tests") + 1] == "AccountRatingServiceTest"
    assert [cmd[i + 1] for i, a in enumerate(cmd) if a == "--source-dir"] == [SVC, TEST]
    assert "start" not in cmd and "NoTestRun" not in cmd


def test_failure_fetches_the_report(repo: Path, fake_sf) -> None:
    calls, responses = fake_sf
    responses += [FAILED_VALIDATE, FAILED_REPORT]
    record = vr.validate(repo, "REQ-account-rating", base="main")
    assert record["status"] == "failed"
    assert calls[1][:4] == ["sf", "project", "deploy", "report"]
    assert calls[1][calls[1].index("--job-id") + 1] == "0Af000000000002"
    problems = "\n".join(record["problems"])
    assert "Variable does not exist" in problems
    assert "AccountRatingServiceTest.bulkOf200 failed" in problems
    assert "criterion 3: AccountRatingServiceTest.bulkOf200 failed" in problems
    assert "coverage AccountRatingService: 60.0% < 85%" in problems


def test_low_coverage_fails(repo: Path, fake_sf) -> None:
    _, responses = fake_sf
    responses.append(success(not_covered="4"))  # 80%
    record = vr.validate(repo, "REQ-account-rating", base="main")
    assert record["status"] == "failed"
    assert record["coverage"][0] == {"name": "AccountRatingService", "percent": 80.0, "floor": 85, "ok": False}


def test_class_missing_from_coverage_fails(repo: Path, fake_sf) -> None:
    _, responses = fake_sf
    env = success()
    env["result"]["details"]["runTestResult"]["codeCoverage"] = []
    responses.append(env)
    record = vr.validate(repo, "REQ-account-rating", base="main")
    assert record["coverage"][0]["ok"] is False and record["status"] == "failed"


def test_test_that_did_not_run_fails(repo: Path, fake_sf) -> None:
    _, responses = fake_sf
    env = success()
    env["result"]["details"]["runTestResult"]["successes"].pop()
    responses.append(env)
    record = vr.validate(repo, "REQ-account-rating", base="main")
    assert {"criterion": 3, "test": "AccountRatingServiceTest.bulkOf200", "result": "not-run"} in record["criteria"]
    assert record["status"] == "failed"


def test_not_check_only_is_an_alarm(repo: Path, fake_sf) -> None:
    _, responses = fake_sf
    responses.append(success(check_only=False))
    with pytest.raises(vr.ValidationError, match="not check-only"):
        vr.validate(repo, "REQ-account-rating", base="main")


def test_no_review_no_validation(repo: Path, fake_sf) -> None:
    calls, _ = fake_sf
    (repo / "tasks" / "REQ-account-rating.review.json").unlink()
    with pytest.raises(vr.ValidationError, match="review not found"):
        vr.validate(repo, "REQ-account-rating", base="main")
    assert calls == [], "sf must not run before the review gate passes"


def test_unplanned_change_blocks_validation(repo: Path, fake_sf) -> None:
    calls, _ = fake_sf
    write(repo, SRC + "profiles/Admin.profile-meta.xml", "<Profile/>")
    with pytest.raises(vr.ValidationError, match="not in the plan"):
        vr.validate(repo, "REQ-account-rating", base="main")
    assert calls == []


def test_commands_pass_the_guard(repo: Path) -> None:
    plan = json.loads((repo / "tasks" / "REQ-account-rating.plan.json").read_text(encoding="utf-8"))
    vr.guarded(vr.validate_command(plan, "pipeline-dev"), repo)
    vr.guarded(vr.report_command("0Af000000000002", "pipeline-dev"), repo)
    with pytest.raises(vr.ValidationError, match="G1"):
        vr.guarded(vr.validate_command(plan, "production"), repo)


def test_plan_without_test_classes_runs_local_tests() -> None:
    cmd = vr.validate_command({"files": [{"path": SRC + "objects/A__c/A__c.object-meta.xml"}], "test_classes": []},
                              "pipeline-dev")
    assert cmd[cmd.index("--test-level") + 1] == "RunLocalTests" and "--tests" not in cmd


def test_cli_from_saved_json(repo: Path, tmp_path_factory) -> None:
    saved = tmp_path_factory.mktemp("out") / "validate.json"
    saved.write_text("Warning: something first\n" + json.dumps(success()), encoding="utf-8")
    record = vr.validate(repo, "REQ-account-rating", from_json=saved, base="main")
    assert record["status"] == "passed"
    saved.write_text(json.dumps(FAILED_VALIDATE), encoding="utf-8")
    with pytest.raises(vr.ValidationError, match="deploy report --job-id 0Af000000000002"):
        vr.validate(repo, "REQ-account-rating", from_json=saved, base="main")


def test_validation_files_are_not_tasks(repo: Path, fake_sf) -> None:
    _, responses = fake_sf
    responses.append(success())
    vr.validate(repo, "REQ-account-rating", base="main")
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "gaps_to_tasks.py"), "--out", str(repo / "tasks"),
                          "validate"], capture_output=True, text=True)
    assert out.returncode == 0 and "1 valid, 0 invalid" in out.stdout


# --- the pull request ----------------------------------------------------------------


def test_pr_body_after_a_passed_validation(repo: Path, fake_sf) -> None:
    _, responses = fake_sf
    responses.append(success())
    vr.validate(repo, "REQ-account-rating", base="main")
    title, body = pr_body.build(repo, "REQ-account-rating", base="main")
    assert title == "[pipeline] REQ-account-rating: Rate accounts by revenue"
    assert "| 1 | Rich accounts are Hot. | `AccountRatingServiceTest.richAccountsAreHot` | ✅ passed |" in body
    assert "| 4 | Org Assessment check BR-11.1" in body and "after deploy: re-run the assessment" in body
    assert "| `AccountRatingService` | 95.0% | 85% |" in body
    assert "Job `0Af000000000001`" in body and "nothing was deployed" in body
    assert "Add a System.runAs case." in body
    assert "Ratings set by hand are overwritten." in body
    assert "sf project deploy start --source-dir " + SVC in body
    assert "--target-org <your-org>" in body


def test_pr_body_refuses_a_failed_validation(repo: Path, fake_sf) -> None:
    _, responses = fake_sf
    responses += [FAILED_VALIDATE, FAILED_REPORT]
    vr.validate(repo, "REQ-account-rating", base="main")
    with pytest.raises(pr_body.BodyError, match="validation has not passed"):
        pr_body.build(repo, "REQ-account-rating", base="main")


def test_pr_body_refuses_without_validation(repo: Path) -> None:
    with pytest.raises(pr_body.BodyError, match="validation.json not found"):
        pr_body.build(repo, "REQ-account-rating", base="main")


def test_org_assessment_tasks_close_the_loop() -> None:
    task = {"id": "GAP-BR-07.2", "title": "x" * 200}
    assert len(pr_body.title(task)) == 120


def test_task_target_org_is_where_it_validates(repo: Path, fake_sf) -> None:
    """M7: a task with target_org validates in that org, if the config lists it."""
    git(repo, "stash", "-u", "-q")
    git(repo, "switch", "-q", "main")
    write(repo, "pipeline.config.json", '{"devOrgAlias": "pipeline-dev", "extraOrgAliases": ["agentforce-dev"], '
                                        '"minCoveragePerClass": 85, "reviewRounds": 2}')
    git(repo, "commit", "-q", "-am", "second org")
    git(repo, "switch", "-q", "pipeline/REQ-account-rating")
    git(repo, "merge", "-q", "main")
    git(repo, "stash", "pop", "-q")
    allowed_gate(repo, "agentforce-dev")
    path = repo / "tasks" / "REQ-account-rating.json"
    task = json.loads(path.read_text(encoding="utf-8"))
    task["target_org"] = "agentforce-dev"
    task["triage"]["content_sha256"] = g2t.content_sha256(task)
    path.write_text(g2t.dumps(task), encoding="utf-8")
    calls, responses = fake_sf
    responses.append(success())
    record = vr.validate(repo, "REQ-account-rating", base="main")
    assert record["target_org"] == "agentforce-dev"
    (cmd,) = calls
    assert cmd[cmd.index("--target-org") + 1] == "agentforce-dev"
