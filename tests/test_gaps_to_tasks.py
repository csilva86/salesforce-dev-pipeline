"""M1: the task contract and triage. Gaps from Org Assessment (and written
requirements) become schema-valid tasks; only the right ones are `ready`."""

from __future__ import annotations

import copy
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gaps_to_tasks as g2t  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures"
GAPS = FIXTURES / "gaps.sample.json"
REQUIREMENT = FIXTURES / "requirement.sample.json"


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gaps_to_tasks.py"), *args],
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.fixture()
def report() -> dict:
    return json.loads(GAPS.read_text(encoding="utf-8"))


@pytest.fixture()
def tasks(tmp_path: Path) -> dict[str, dict]:
    result = run("--out", str(tmp_path), "from-gaps", str(GAPS))
    assert result.returncode == 0, result.stderr
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in tmp_path.glob("*.json")}


# --- triage ------------------------------------------------------------------

EXPECTED = {
    "GAP-BR-05.1": ("admin-action", "not-for-pipeline"),  # licenses_available
    "GAP-BR-07.2": ("metadata", "ready"),  # picklist_values
    "GAP-BR-02.1": ("metadata", "ready"),  # objects_exist, custom only
    "GAP-BR-03.1": ("admin-action", "not-for-pipeline"),  # objects_exist, standard only
    "GAP-BR-03.2": ("metadata", "needs-confirmation"),  # objects_exist, mixed
    "GAP-BR-04.1": ("metadata", "ready"),  # object_access
    "GAP-BR-04.2": ("metadata", "ready"),  # system_permissions_absent
    "GAP-BR-06.1": ("code", "needs-confirmation"),  # no_legacy_automation
    "GAP-BR-08.1": ("admin-action", "not-for-pipeline"),  # limit_usage_below
    "GAP-BR-10.1": ("metadata", "needs-confirmation"),  # unknown rule type -> by area
    "GAP-BR-02.2": ("metadata", "needs-confirmation"),  # object missing in another gap
    "GAP-BR-04.3": ("metadata", "needs-confirmation"),  # profile, not a permission set
}


def test_one_task_per_gap(tasks: dict, report: dict) -> None:
    assert set(tasks) == {f"GAP-{g['check_id']}" for g in report["gaps"]}


@pytest.mark.parametrize("task_id,expected", EXPECTED.items())
def test_triage(tasks: dict, task_id: str, expected: tuple[str, str]) -> None:
    assert (tasks[task_id]["kind"], tasks[task_id]["status"]) == expected


def test_unknown_rule_falls_back_to_area(tasks: dict) -> None:
    assert tasks["GAP-BR-10.1"]["triage"]["basis"] == "area"
    assert tasks["GAP-BR-07.2"]["triage"]["basis"] == "rule-type"


def test_unknown_area_and_rule_is_out_of_scope(report: dict) -> None:
    gap = copy.deepcopy(report["gaps"][0])
    gap.update(area="sharing", rule={"type": "owd_private"})
    task = g2t.task_from_gap(gap, report, "0" * 64)
    assert (task["kind"], task["status"], task["area"]) == ("out-of-scope", "not-for-pipeline", "other")
    assert g2t.validation_errors(task) == []


def test_task_waits_for_a_missing_object(tasks: dict) -> None:
    assert "Depends on BR-02.1" in tasks["GAP-BR-02.2"]["triage"]["reason"]
    # the gap that reports the object missing does not depend on itself
    assert "Depends on" not in tasks["GAP-BR-02.1"]["triage"]["reason"]


def test_dependency_on_a_feature_the_admin_enables(report: dict) -> None:
    """Regression from a real assessment: access to Quote while Quote itself is missing."""
    quote_missing = {
        "check_id": "BR-01.2", "business_rule_id": "BR-01", "area": "objects-config", "severity": "high",
        "status": "not_met", "summary": "Quote missing.", "rule": {"type": "objects_exist", "objects": ["Quote"]},
        "evidence": [{"file": "objects-config/sobjects.json", "values": {"found": [], "missing": ["Quote"]}}],
    }
    quote_access = {
        "check_id": "BR-01.3", "business_rule_id": "BR-01", "area": "permissions", "severity": "medium",
        "status": "not_met", "summary": "No access.",
        "rule": {"type": "object_access", "permission_sets": ["Sales_Rep"], "object": "Quote", "access": ["read"]},
        "evidence": [],
    }
    rep = {**report, "gaps": [quote_missing, quote_access]}
    first, second = (g2t.task_from_gap(g, rep, "0" * 64) for g in rep["gaps"])
    assert (first["kind"], first["status"]) == ("admin-action", "not-for-pipeline")
    assert (second["kind"], second["status"]) == ("metadata", "needs-confirmation")
    assert "Depends on BR-01.2" in second["triage"]["reason"]


def test_profiles_are_not_edited(tasks: dict) -> None:
    assert "looks like a profile" in tasks["GAP-BR-04.3"]["triage"]["reason"]
    assert "looks like a profile" not in tasks["GAP-BR-04.1"]["triage"]["reason"]


def test_record_ids_are_masked(tasks: dict) -> None:
    ev = tasks["GAP-BR-04.3"]["evidence"][0]
    assert ev["where"]["ParentId"] == g2t.REDACTED_ID
    assert ev["values"]["OwnerId"] == g2t.REDACTED_ID
    assert ev["where"]["SobjectType"] == "Contact" and ev["values"]["Name"] == "Standard User"
    text = json.dumps(tasks)
    assert "0PSaj00000bnqD9GAI" not in text and "005aj000001AbCdEAF" not in text


@pytest.mark.parametrize(
    "key,value,masked",
    [
        ("ParentId", "0PSaj00000bnqD9GAI", True),
        ("Id", "001000000000001", True),
        ("record", "0050b000004XyZaAAK", True),
        ("Name", "PermissionsRead", False),  # 15 letters, no digit
        ("Name", "Library_Book__c", False),
        ("total", 15, False),
        ("label", "a0B5j00000Zz9Q1", False),  # id-shaped but not starting with 0 and not an *Id key
    ],
)
def test_id_detection(key: str, value, masked: bool) -> None:
    assert g2t._looks_like_id(key, value) is masked


def test_legacy_automation_never_targets_a_new_flow(tasks: dict) -> None:
    task = tasks["GAP-BR-06.1"]
    assert "Apex trigger handler" in task["triage"]["reason"]
    assert any("200-record" in a for a in task["acceptance"])


# --- task content --------------------------------------------------------------


def test_every_task_is_valid(tasks: dict) -> None:
    v = g2t.validator()
    for task in tasks.values():
        assert g2t.validation_errors(task, v) == [], task["id"]


def test_acceptance_ends_with_the_closed_loop(tasks: dict) -> None:
    for tid, task in tasks.items():
        check_id = task["origin"]["check_id"]
        assert task["acceptance"][-1] == f"Org Assessment check {check_id} reports met when the assessment is run again."
        assert len(task["acceptance"]) >= 2 or task["kind"] != "metadata", tid


def test_acceptance_is_specific_to_the_rule(tasks: dict) -> None:
    assert tasks["GAP-BR-02.1"]["acceptance"][0] == "Object Book_Loan__c exists in the org."
    assert tasks["GAP-BR-04.1"]["acceptance"][0] == "Permission set Sales_Rep grants Read and Edit on Account."
    assert tasks["GAP-BR-04.2"]["acceptance"][0] == "Permission set Sales_Rep does not grant ModifyAllData and ViewAllData."
    picklist = tasks["GAP-BR-07.2"]["acceptance"]
    assert "exactly Price, Competitor, No Budget and Timing" in picklist[0]
    assert "in this order" in picklist[1]


def test_origin_links_back_without_paths(tasks: dict) -> None:
    digest = hashlib.sha256(GAPS.read_bytes()).hexdigest()
    for task in tasks.values():
        assert task["origin"]["gaps_sha256"] == digest
        text = json.dumps(task)
        assert "snapshots/" not in text and "reports/" not in text, "G7: paths that name the org stay out"


def test_evidence_is_trimmed(report: dict) -> None:
    gap = copy.deepcopy(report["gaps"][2])
    gap["evidence"] = [{"file": f"f{i}.json", "values": {"rows": list(range(500))}, "raw": "x"} for i in range(40)]
    task = g2t.task_from_gap(gap, report, "0" * 64)
    assert len(task["evidence"]) == g2t.MAX_EVIDENCE
    rows = task["evidence"][0]["values"]["rows"]
    assert len(rows) == g2t.MAX_LIST + 1 and rows[-1] == "… 475 more"
    assert "raw" not in task["evidence"][0]
    assert g2t.validation_errors(task) == []


def test_output_is_deterministic(tmp_path: Path) -> None:
    a, b = tmp_path / "a", tmp_path / "b"
    assert run("--out", str(a), "from-gaps", str(GAPS)).returncode == 0
    assert run("--out", str(b), "from-gaps", str(GAPS)).returncode == 0
    for f in a.glob("*.json"):
        assert f.read_bytes() == (b / f.name).read_bytes()
        assert b"\r\n" not in f.read_bytes()


def test_task_ids_are_safe_file_names() -> None:
    assert g2t.task_id("GAP", "BR 07/2:x") == "GAP-BR-07-2-x"
    with pytest.raises(g2t.TaskError):
        g2t.task_id("GAP", "///")


# --- command line ----------------------------------------------------------------


def test_summary_and_not_assessed_warning(tmp_path: Path) -> None:
    result = run("--out", str(tmp_path), "from-gaps", str(GAPS))
    assert "4 ready, 5 need confirmation, 3 not for the pipeline" in result.stdout
    assert "BR-09.1" in result.stderr


def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    result = run("--out", str(tmp_path / "t"), "from-gaps", str(GAPS), "--dry-run")
    assert result.returncode == 0 and "would write 12" in result.stdout
    assert not (tmp_path / "t").exists()


def test_only_selected_checks(tmp_path: Path) -> None:
    result = run("--out", str(tmp_path), "from-gaps", str(GAPS), "--only", "BR-07.2", "BR-04.1")
    assert result.returncode == 0
    assert sorted(p.stem for p in tmp_path.glob("*.json")) == ["GAP-BR-04.1", "GAP-BR-07.2"]
    bad = run("--out", str(tmp_path), "from-gaps", str(GAPS), "--only", "BR-99.9", "--dry-run")
    assert bad.returncode == 2 and "BR-99.9" in bad.stderr


def test_never_overwrites_without_force(tmp_path: Path) -> None:
    assert run("--out", str(tmp_path), "from-gaps", str(GAPS)).returncode == 0
    target = tmp_path / "GAP-BR-07.2.json"
    target.write_text(target.read_text(encoding="utf-8").replace('"high"', '"low"', 1), encoding="utf-8")
    edited = target.read_bytes()
    again = run("--out", str(tmp_path), "from-gaps", str(GAPS))
    assert again.returncode == 2 and "already exist" in again.stderr
    assert target.read_bytes() == edited
    assert run("--out", str(tmp_path), "from-gaps", str(GAPS), "--force").returncode == 0
    assert target.read_bytes() != edited


@pytest.mark.parametrize(
    "content,message",
    [
        ("not json", "not valid JSON"),
        ("[]", "expected an object"),
        ('{"generated_at": "x"}', "missing gaps"),
        ('{"generated_at": "x", "gaps": [{"check_id": "A"}]}', "missing business_rule_id"),
        (
            '{"generated_at": "x", "gaps": [{"check_id": "A", "business_rule_id": "B", "area": "limits",'
            ' "severity": "high", "status": "met", "summary": "s"}]}',
            "is not a gap",
        ),
        (
            '{"generated_at": "x", "gaps": [{"check_id": "A", "business_rule_id": "B", "area": "limits",'
            ' "severity": "urgent", "status": "not_met", "summary": "s"}]}',
            "severity",
        ),
    ],
)
def test_bad_gaps_file(tmp_path: Path, content: str, message: str) -> None:
    f = tmp_path / "gaps.json"
    f.write_text(content, encoding="utf-8")
    result = run("--out", str(tmp_path / "t"), "from-gaps", str(f))
    assert result.returncode == 2
    assert message in result.stderr
    assert not (tmp_path / "t").exists()


def test_no_gaps(tmp_path: Path) -> None:
    f = tmp_path / "gaps.json"
    f.write_text('{"generated_at": "x", "gaps": [], "not_assessed": []}', encoding="utf-8")
    result = run("--out", str(tmp_path / "t"), "from-gaps", str(f))
    assert result.returncode == 0 and "No gaps" in result.stdout


# --- written requirements and confirmation ---------------------------------------


def test_requirement_needs_confirmation_then_ready(tmp_path: Path) -> None:
    made = run("--out", str(tmp_path), "from-requirement", str(REQUIREMENT))
    assert made.returncode == 0, made.stderr
    path = tmp_path / "REQ-loss-reason-required.json"
    task = json.loads(path.read_text(encoding="utf-8"))
    assert (task["source"], task["status"]) == ("requirement", "needs-confirmation")
    assert "confirmed_at" not in task["triage"]
    original = json.loads(REQUIREMENT.read_text(encoding="utf-8"))["text"]
    assert task["origin"]["text_sha256"] == hashlib.sha256(original.encode()).hexdigest()

    done = run("--out", str(tmp_path), "confirm", "REQ-loss-reason-required")
    assert done.returncode == 0, done.stderr
    task = json.loads(path.read_text(encoding="utf-8"))
    assert task["status"] == "ready" and task["triage"]["confirmed_at"]
    assert g2t.validation_errors(task) == []

    twice = run("--out", str(tmp_path), "confirm", "REQ-loss-reason-required")
    assert twice.returncode == 2 and "only 'needs-confirmation'" in twice.stderr


def test_confirm_refuses_admin_actions(tmp_path: Path) -> None:
    assert run("--out", str(tmp_path), "from-gaps", str(GAPS)).returncode == 0
    result = run("--out", str(tmp_path), "confirm", "GAP-BR-05.1")
    assert result.returncode == 2
    assert json.loads((tmp_path / "GAP-BR-05.1.json").read_text(encoding="utf-8"))["status"] == "not-for-pipeline"


def test_requirement_without_text_is_refused(tmp_path: Path) -> None:
    req = json.loads(REQUIREMENT.read_text(encoding="utf-8"))
    req["text"] = "  "
    f = tmp_path / "r.json"
    f.write_text(json.dumps(req), encoding="utf-8")
    result = run("--out", str(tmp_path / "t"), "from-requirement", str(f))
    assert result.returncode == 2 and "'text'" in result.stderr


# --- the schema itself -----------------------------------------------------------


@pytest.fixture()
def good(tasks: dict) -> dict:
    return copy.deepcopy(tasks["GAP-BR-07.2"])


@pytest.mark.parametrize(
    "mutate,where",
    [
        (lambda t: t.update(extra=1), "(task)"),
        (lambda t: t.update(acceptance=[]), "acceptance"),
        (lambda t: t.update(kind="flow"), "kind"),
        (lambda t: t.update(status="done"), "status"),
        (lambda t: t.update(kind="admin-action"), "status"),  # admin actions are never ready
        (lambda t: t.update(id="REQ-BR-07.2"), "id"),  # gap tasks are GAP-*
        (lambda t: t.update(id="GAP-../../x"), "id"),
        (lambda t: t["origin"].pop("gaps_sha256"), "origin"),
        (lambda t: t["origin"].update(path="C:/clients/acme/gaps.json"), "origin"),
        (lambda t: t.pop("rule"), "(task)"),
        (lambda t: t["evidence"].append({"file": "x", "secret": 1}), "evidence"),
        (lambda t: t.update(severity="urgent"), "severity"),
    ],
)
def test_schema_rejects(good: dict, mutate, where: str) -> None:
    mutate(good)
    errors = g2t.validation_errors(good)
    assert errors, "schema accepted an invalid task"
    assert any(e.startswith(where) for e in errors), errors


def test_schema_requires_confirmation_for_ready_requirements(tmp_path: Path) -> None:
    assert run("--out", str(tmp_path), "from-requirement", str(REQUIREMENT)).returncode == 0
    task = json.loads((tmp_path / "REQ-loss-reason-required.json").read_text(encoding="utf-8"))
    task["status"] = "ready"  # an agent flipping the status by hand
    assert any("confirmed_at" in e for e in g2t.validation_errors(task))


def test_validate_command(tmp_path: Path) -> None:
    assert run("--out", str(tmp_path), "from-gaps", str(GAPS)).returncode == 0
    ok = run("--out", str(tmp_path), "validate")
    assert ok.returncode == 0 and "12 valid, 0 invalid" in ok.stdout
    (tmp_path / "GAP-BR-07.2.json").rename(tmp_path / "GAP-wrong.json")
    (tmp_path / "GAP-BR-04.1.json").write_text("{", encoding="utf-8")
    bad = run("--out", str(tmp_path), "validate")
    assert bad.returncode == 1 and "10 valid, 2 invalid" in bad.stdout
    assert "does not match id" in bad.stdout


def test_repository_tasks_are_valid() -> None:
    """Whatever is committed under tasks/ must pass the contract."""
    result = run("validate")
    assert result.returncode == 0, result.stdout


def test_output_survives_a_windows_pipe(tmp_path: Path) -> None:
    """A title with characters outside cp1252 must not crash the script when stdout is a pipe."""
    req = json.loads(REQUIREMENT.read_text(encoding="utf-8"))
    req["title"] = "Ação → Hot ✅ for accounts ≥ 1,000,000"
    f = tmp_path / "r.json"
    f.write_text(json.dumps(req, ensure_ascii=False), encoding="utf-8")
    env = {**__import__("os").environ, "PYTHONIOENCODING": "cp1252"}
    result = subprocess.run([sys.executable, str(ROOT / "scripts" / "gaps_to_tasks.py"), "--out", str(tmp_path / "t"),
                             "from-requirement", str(f)], capture_output=True, env=env, timeout=60)
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert "Ação → Hot ✅" in result.stdout.decode("utf-8")


# --- M5: fingerprints, reopen and exceptions ---------------------------------------------


def test_ready_gap_tasks_carry_a_fingerprint(tasks: dict) -> None:
    for task in tasks.values():
        if task["status"] == "ready":
            assert task["triage"]["content_sha256"] == g2t.content_sha256(task)
        else:
            assert "content_sha256" not in task["triage"]


def test_fingerprint_covers_what_a_person_agreed_to(tasks: dict) -> None:
    task = copy.deepcopy(tasks["GAP-BR-07.2"])
    before = g2t.content_sha256(task)
    task["acceptance"].append("A new criterion.")
    assert g2t.content_sha256(task) != before
    task = copy.deepcopy(tasks["GAP-BR-07.2"])
    task["evidence"] = []  # evidence is not part of the agreement
    assert g2t.content_sha256(task) == before


def test_reopen_then_confirm(tmp_path: Path) -> None:
    assert run("--out", str(tmp_path), "from-requirement", str(REQUIREMENT)).returncode == 0
    path = tmp_path / "REQ-loss-reason-required.json"
    assert run("--out", str(tmp_path), "confirm", "REQ-loss-reason-required").returncode == 0
    confirmed = json.loads(path.read_text(encoding="utf-8"))
    assert confirmed["triage"]["content_sha256"] == g2t.content_sha256(confirmed)

    reopened = run("--out", str(tmp_path), "reopen", "REQ-loss-reason-required")
    assert reopened.returncode == 0, reopened.stderr
    task = json.loads(path.read_text(encoding="utf-8"))
    assert task["status"] == "needs-confirmation"
    assert "confirmed_at" not in task["triage"] and "content_sha256" not in task["triage"]

    task["acceptance"].append("A Closed Lost opportunity keeps its reason after an edit.")
    path.write_text(g2t.dumps(task), encoding="utf-8")
    assert run("--out", str(tmp_path), "confirm", "REQ-loss-reason-required").returncode == 0
    final = json.loads(path.read_text(encoding="utf-8"))
    assert final["triage"]["content_sha256"] == g2t.content_sha256(final)
    assert len(final["acceptance"]) == 3


def test_reopen_only_ready_tasks(tmp_path: Path) -> None:
    assert run("--out", str(tmp_path), "from-gaps", str(GAPS)).returncode == 0
    for tid in ("GAP-BR-05.1", "GAP-BR-06.1"):
        out = run("--out", str(tmp_path), "reopen", tid)
        assert out.returncode == 2 and "only 'ready' tasks are reopened" in out.stderr


def test_exceptions_in_a_requirement(tmp_path: Path) -> None:
    req = json.loads(REQUIREMENT.read_text(encoding="utf-8"))
    req["exceptions"] = [{"rule": "APX-USER-MODE", "scope": "LossReasonAudit",
                          "reason": "Audit rows must be written even for users without access to them."}]
    f = tmp_path / "r.json"
    f.write_text(json.dumps(req), encoding="utf-8")
    assert run("--out", str(tmp_path / "t"), "from-requirement", str(f)).returncode == 0
    task = json.loads((tmp_path / "t" / "REQ-loss-reason-required.json").read_text(encoding="utf-8"))
    assert task["exceptions"][0]["scope"] == "LossReasonAudit"
    assert g2t.validation_errors(task) == []


@pytest.mark.parametrize(
    "exc",
    [
        {"rule": "APX-LOOP-SOQL", "scope": "X", "reason": "Loops are never excepted, whatever the reason."},
        {"rule": "APX-USER-MODE", "scope": "X", "reason": "too short"},
        {"rule": "APX-USER-MODE", "scope": "../x", "reason": "A long enough reason for the exception."},
    ],
)
def test_schema_limits_exceptions(good: dict, exc: dict) -> None:
    good["exceptions"] = [exc]
    assert any(e.startswith("exceptions") for e in g2t.validation_errors(good))
