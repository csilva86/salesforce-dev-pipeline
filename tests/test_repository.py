"""Repository invariants: the guard is wired in, the config is sane, CI runs
the checks the design promises, and secrets cannot be committed by accident."""

from __future__ import annotations

import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_json(rel: str) -> dict:
    return json.loads((ROOT / rel).read_text(encoding="utf-8"))


def test_pipeline_config() -> None:
    cfg = load_json("pipeline.config.json")
    assert re.fullmatch(r"[A-Za-z0-9_.-]+", cfg["devOrgAlias"])
    assert cfg["minCoveragePerClass"] >= 85
    assert cfg["reviewRounds"] == 2


def test_sfdx_project() -> None:
    proj = load_json("sfdx-project.json")
    dirs = proj["packageDirectories"]
    assert [d["path"] for d in dirs] == ["force-app"]
    assert dirs[0]["default"] is True
    assert re.fullmatch(r"\d+\.0", proj["sourceApiVersion"])


def test_guard_is_wired_for_every_risky_tool() -> None:
    settings = load_json(".claude/settings.json")
    entries = settings["hooks"]["PreToolUse"]
    guard = [e for e in entries if any("guard_sf.py" in " ".join(h.get("args", [])) for h in e["hooks"])]
    assert guard, "guard_sf.py is not registered as a PreToolUse hook"
    matcher = set(guard[0]["matcher"].split("|"))
    for tool in ("Bash", "PowerShell", "Write", "Edit", "MultiEdit", "NotebookEdit", "Read", "mcp__.*"):
        assert tool in matcher, f"{tool} is not guarded"
    assert all(h.get("onFailure") == "block" for h in guard[0]["hooks"])


def test_deny_list_backs_up_the_guard() -> None:
    deny = set(load_json(".claude/settings.json")["permissions"]["deny"])
    for rule in (
        "Bash(sf project deploy start:*)",
        "Bash(sf project deploy quick:*)",
        "Bash(sf data delete:*)",
        "Bash(sf org display:*)",
        "Bash(sfdx:*)",
    ):
        assert rule in deny
    # validate and apex run test must stay usable
    assert "Bash(sf project deploy:*)" not in deny
    assert "Bash(sf apex run:*)" not in deny


def test_ci_runs_all_checks() -> None:
    ci = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    jobs = ci["jobs"]
    assert {"guardrails", "code-analyzer", "jest", "secrets"} <= set(jobs)
    steps = lambda job: " ".join(str(s.get("run", "")) + str(s.get("uses", "")) for s in jobs[job]["steps"])  # noqa: E731
    assert "pytest" in steps("guardrails")
    assert "--severity-threshold 3" in steps("code-analyzer")
    assert "test:unit" in steps("jest")
    assert "gitleaks" in steps("secrets")
    assert ci["permissions"] == {"contents": "read"}


def test_ci_never_touches_an_org() -> None:
    text = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    for forbidden in ("org login", "deploy start", "deploy validate", "SFDX_AUTH_URL", "target-org"):
        assert forbidden not in text


def test_gitignore_keeps_secrets_and_client_data_out() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    for entry in (".sf/", ".sfdx/", ".env", "*.key", "node_modules/", "snapshots/", "reports/"):
        assert entry in ignored


def test_jest_passes_with_no_tests() -> None:
    scripts = load_json("package.json")["scripts"]
    assert scripts["test:unit"].endswith("-- --passWithNoTests")


def test_claude_md_states_the_guardrails() -> None:
    text = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
    for marker in ("G1", "G2", "G3", "G4", "G5", "G6", "G7", "deploy validate", "pipeline-dev"):
        assert marker in text
