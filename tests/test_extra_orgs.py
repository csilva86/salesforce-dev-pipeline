"""M7: a second org for check-only validation (agentforce-dev).

extraOrgAliases in pipeline.config.json adds orgs with exactly the same
command allowlist as the dev org; a task chooses one with `target_org`."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / ".claude" / "hooks" / "guard_sf.py"
sys.path.insert(0, str(ROOT / "scripts"))

import gaps_to_tasks as g2t  # noqa: E402
import validate_run as vr  # noqa: E402

DEV, EXTRA = "pipeline-dev", "agentforce-dev"


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    cfg = {"devOrgAlias": DEV, "extraOrgAliases": [EXTRA], "minCoveragePerClass": 85, "reviewRounds": 2}
    (tmp_path / "pipeline.config.json").write_text(json.dumps(cfg), encoding="utf-8")
    return tmp_path


def hook(project: Path, command: str) -> subprocess.CompletedProcess:
    event = json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    return subprocess.run([sys.executable, str(HOOK)], input=event.encode("utf-8"), capture_output=True,
                          env=env, timeout=30)


@pytest.mark.parametrize("command", [
    f"sf project deploy validate --source-dir force-app --target-org {EXTRA} --test-level RunLocalTests",
    f'sf data query --query "SELECT Id FROM Account" --target-org {EXTRA}',
    f"sf project retrieve start --metadata ApexClass:AgentAccountSearch --target-org {EXTRA}",
    f"sf apex run test --class-names AgentAccountSearchTest --target-org {EXTRA}",
])
def test_extra_org_gets_the_read_and_validate_commands(project: Path, command: str) -> None:
    result = hook(project, command)
    assert result.returncode == 0, result.stderr.decode("utf-8")


@pytest.mark.parametrize(("command", "reason"), [
    (f"sf project deploy start --source-dir force-app --target-org {EXTRA}", "G2"),
    (f"sf data create record --sobject Task --values \"Subject=x\" --target-org {EXTRA}", "G3"),
    (f"sf apex run --file x.apex --target-org {EXTRA}", "G3"),
    ('sf data query --query "SELECT Id FROM Account" --target-org production', "G1"),
])
def test_extra_org_keeps_every_other_rule(project: Path, command: str, reason: str) -> None:
    result = hook(project, command)
    assert result.returncode == 2
    assert reason in result.stderr.decode("utf-8")


@pytest.mark.parametrize("extra", ["agentforce-dev", ["prod; rm -rf /"], [42], [""]])
def test_bad_extra_aliases_block(tmp_path: Path, extra) -> None:
    (tmp_path / "pipeline.config.json").write_text(json.dumps({"devOrgAlias": DEV, "extraOrgAliases": extra}),
                                                   encoding="utf-8")
    assert hook(tmp_path, f'sf data query -q "SELECT Id FROM A" -o {DEV}').returncode == 2


def test_repository_config_lists_agentforce_dev() -> None:
    cfg = json.loads((ROOT / "pipeline.config.json").read_text(encoding="utf-8"))
    if "engine" in cfg:  # a client's construction repository (scripts/client_repo.py): its own org only
        assert cfg["extraOrgAliases"] == []
        return
    assert cfg["devOrgAlias"] == DEV
    assert cfg["extraOrgAliases"] == [EXTRA]


def test_target_alias_defaults_to_the_dev_org(project: Path) -> None:
    cfg = vr.load_config(project)
    assert vr.target_alias({}, cfg) == DEV
    assert vr.target_alias({"target_org": EXTRA}, cfg) == EXTRA
    with pytest.raises(vr.ValidationError, match="not a pipeline org"):
        vr.target_alias({"target_org": "production"}, cfg)


def requirement(**extra) -> dict:
    return {"id": "agent-account-search", "title": "Find an account for the agent",
            "business_rule": "The agent finds accounts by name in user mode.", "acceptance": ["Finds by name."],
            "area": "other", "severity": "medium", "kind": "code", **extra}


def test_requirement_carries_target_org_and_stays_valid() -> None:
    task = g2t.task_from_requirement(requirement(target_org=EXTRA), b"text")
    assert task["target_org"] == EXTRA
    assert g2t.validation_errors(task) == []


def test_fingerprint_covers_target_org() -> None:
    a = g2t.task_from_requirement(requirement(target_org=EXTRA), b"text")
    b = dict(a, target_org=DEV)
    assert g2t.content_sha256(a) != g2t.content_sha256(b)


def test_old_fingerprints_are_unchanged() -> None:
    """Tasks confirmed before target_org existed keep matching their fingerprint."""
    for path in sorted((ROOT / "tasks").glob("*.json")):
        if path.name.count(".") > 1:
            continue
        task = json.loads(path.read_text(encoding="utf-8"))
        recorded = (task.get("triage") or {}).get("content_sha256")
        if recorded:
            assert g2t.content_sha256(task) == recorded, path.name


def test_schema_rejects_a_bad_target_org() -> None:
    task = g2t.task_from_requirement(requirement(target_org="prod; rm -rf /"), b"text")
    assert any("target_org" in e for e in g2t.validation_errors(task))
