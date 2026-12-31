"""The org gate (scripts/check_org.py): the pipeline never touches production (G8)."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_org  # noqa: E402


@pytest.fixture()
def repo(tmp_path: Path) -> Path:
    (tmp_path / "pipeline.config.json").write_text(
        json.dumps({"devOrgAlias": "client-uat", "minCoveragePerClass": 85, "reviewRounds": 2}), encoding="utf-8")
    return tmp_path


def answer(**org):
    record = {"Id": "00D000000000001", "Name": "Acme UAT", "OrganizationType": "Enterprise Edition",
              "IsSandbox": False, "TrialExpirationDate": None, "InstanceName": "CS1", **org}
    return lambda argv, root: {"status": 0, "result": {"records": [record]}}


@pytest.mark.parametrize("org,allowed", [({"IsSandbox": True}, True), ({"OrganizationType": "Developer Edition"}, True),
                                         ({"TrialExpirationDate": "2027-01-30"}, True), ({}, False),
                                         ({"OrganizationType": "Unlimited Edition"}, False)])
def test_production_is_refused(repo, org, allowed):
    record = check_org.gate(repo, "client-uat", run=answer(**org))
    assert record["allowed"] is allowed
    saved = json.loads((repo / "runs" / "org-gate" / "client-uat.json").read_text(encoding="utf-8"))
    assert saved["allowed"] is allowed and saved["org"]["Name"] == "Acme UAT"


def test_only_pipeline_orgs_are_gated(repo):
    with pytest.raises(check_org.GateError, match="not a pipeline org"):
        check_org.gate(repo, "prod", run=answer(IsSandbox=True))


def test_require_needs_a_recent_allowed_gate(repo):
    with pytest.raises(check_org.GateError, match="no org gate"):
        check_org.require(repo, "client-uat")
    check_org.gate(repo, "client-uat", run=answer())
    with pytest.raises(check_org.GateError, match="refused"):
        check_org.require(repo, "client-uat")
    now = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)
    check_org.gate(repo, "client-uat", run=answer(IsSandbox=True), now=now)
    check_org.require(repo, "client-uat", now=now + timedelta(days=6))
    with pytest.raises(check_org.GateError, match="older than 7 days"):
        check_org.require(repo, "client-uat", now=now + timedelta(days=8))


def test_unreadable_org(repo):
    with pytest.raises(check_org.GateError, match="could not read"):
        check_org.gate(repo, "client-uat", run=lambda argv, root: {"status": 1, "message": "No AuthInfo found"})


def test_the_query_is_read_only_and_allowed_by_the_hook(repo, monkeypatch):
    import validate_run

    monkeypatch.setenv("CLAUDE_PROJECT_DIR", str(repo))
    validate_run.guarded(check_org.query_command("client-uat"), repo)  # raises if the hook would block it
    assert (ROOT / "queries" / "organization.soql").read_text(encoding="utf-8").startswith("SELECT Id, Name")
