"""M2: the subagents and the /develop orchestrator are wired the way the
design says: closed tool lists, the right file lanes, and an orchestrator
whose every command passes the guard."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / ".claude" / "agents"
SKILL = ROOT / ".claude" / "skills" / "develop" / "SKILL.md"
HOOK = ROOT / ".claude" / "hooks" / "guard_sf.py"

sys.path.insert(0, str(ROOT / "scripts"))
import check_scope  # noqa: E402

READ = {"Read", "Grep", "Glob"}
EXPECTED_TOOLS = {
    "planner": READ | {"Write"},
    "dev-apex": READ | {"Write", "Edit"},
    "dev-lwc": READ | {"Write", "Edit"},
    "dev-metadata": READ | {"Write", "Edit"},
    "dev-tests": READ | {"Write", "Edit"},
    "reviewer": READ,
}


def frontmatter(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n(.*)$", text, flags=re.S)
    assert m, f"{path.name}: missing YAML frontmatter"
    return yaml.safe_load(m.group(1)), m.group(2)


def test_exactly_the_expected_agents() -> None:
    assert {p.stem for p in AGENTS.glob("*.md")} == set(EXPECTED_TOOLS)


@pytest.mark.parametrize("name", sorted(EXPECTED_TOOLS))
def test_agent_frontmatter_and_tools(name: str) -> None:
    meta, body = frontmatter(AGENTS / f"{name}.md")
    assert meta["name"] == name
    assert len(meta["description"]) > 40
    tools = {t.strip() for t in meta["tools"].split(",")}
    assert tools == EXPECTED_TOOLS[name], f"{name} tools drifted: {tools}"
    assert "Bash" not in tools and "PowerShell" not in tools, "agents get no shell"
    assert len(body.strip()) > 400


def test_reviewer_is_read_only() -> None:
    meta, _ = frontmatter(AGENTS / "reviewer.md")
    tools = {t.strip() for t in meta["tools"].split(",")}
    assert not tools & {"Write", "Edit", "MultiEdit", "NotebookEdit", "Bash", "PowerShell"}


def test_reviewer_example_is_a_valid_round() -> None:
    from jsonschema import Draft202012Validator

    _, body = frontmatter(AGENTS / "reviewer.md")
    example = json.loads(re.search(r"```json\n(.*?)```", body, flags=re.S).group(1))
    schema = json.loads((ROOT / "contracts" / "review.schema.json").read_text(encoding="utf-8"))
    review = {"schema_version": 1, "task_id": "REQ-account-rating", "rounds": [example]}
    assert list(Draft202012Validator(schema).iter_errors(review)) == []


def test_every_plan_agent_has_a_definition_and_a_lane() -> None:
    schema = json.loads((ROOT / "contracts" / "plan.schema.json").read_text(encoding="utf-8"))
    plan_agents = set(schema["properties"]["files"]["items"]["properties"]["agent"]["enum"])
    assert plan_agents == set(check_scope.AGENT_PATHS)
    assert plan_agents <= {p.stem for p in AGENTS.glob("*.md")}


@pytest.mark.parametrize(
    "name,phrases",
    [
        ("planner", ["tasks/<id>.plan.json", "org-assessment", "Never plan", "profiles", "test_classes"]),
        ("dev-apex", ["WITH USER_MODE", "AccessLevel.USER_MODE", "inside loops", "200 records", "hardcoded",
                      "with sharing", "*Test.cls"]),
        ("dev-tests", ["Assert.areEqual", "SeeAllData", "200 records", "minCoveragePerClass", "@TestSetup"]),
        ("dev-lwc", ["Lightning Data Service", "alternative-text", "__tests__"]),
        ("dev-metadata", ["**Never** profiles", "least privilege", "ModifyAllData", "isActive"]),
        ("planner", ["RETRIEVE: <Type>:<Name>", "`retrieved` array"]),
        ("reviewer", ["review_rules.py", "*called* from a loop", "`>` vs `>=`", "isNotNull", "boundary",
                      "approve` only when", "Only the plan"]),
    ],
)
def test_agent_prompts_carry_the_rules(name: str, phrases: list[str]) -> None:
    _, body = frontmatter(AGENTS / f"{name}.md")
    for phrase in phrases:
        assert phrase in body, f"{name}: missing {phrase!r}"


@pytest.mark.parametrize("name", ["dev-apex", "dev-lwc", "dev-metadata", "dev-tests"])
def test_developers_are_bound_to_the_plan(name: str) -> None:
    _, body = frontmatter(AGENTS / f"{name}.md")
    assert "paths listed in the plan" in body.lower()
    assert "If you need another file, stop" in body


# --- the orchestrator -----------------------------------------------------------


def skill_commands() -> list[str]:
    _, body = frontmatter(SKILL)
    blocks = re.findall(r"```bash\n(.*?)```", body, flags=re.S)
    cmds = []
    for block in blocks:
        for line in block.splitlines():
            line = line.split("  #")[0].strip()
            if line:
                cmds.append(line)
    return cmds


def test_skill_frontmatter() -> None:
    meta, body = frontmatter(SKILL)
    assert meta["name"] == "develop"
    assert "/develop" in meta["description"]
    for agent in EXPECTED_TOOLS:
        assert f"**{agent}**" in body, f"orchestrator never delegates to {agent}"
    assert "RETRIEVE:" in body and "sf project retrieve start" in body


def test_skill_builds_tests_last() -> None:
    _, body = frontmatter(SKILL)
    order = [body.index(f"1. **dev-metadata**"), body.index("2. **dev-apex**"),
             body.index("3. **dev-lwc**"), body.index("4. **dev-tests**")]
    assert order == sorted(order)


def test_skill_stops_where_a_person_decides() -> None:
    _, body = frontmatter(SKILL)
    assert "`needs-confirmation` → show `triage.reason`" in body
    assert "**stop**" in body
    assert "You never:" in body and "run `gaps_to_tasks.py confirm`" in body


def test_skill_runs_the_scope_checks() -> None:
    cmds = skill_commands()
    assert any("check_scope.py <TASK_ID> --plan-only" in c for c in cmds)
    assert any(c.startswith("python scripts/check_scope.py <TASK_ID>") and "--plan-only" not in c for c in cmds)
    assert any("code-analyzer run" in c for c in cmds)
    assert "npm run test:unit" in cmds
    assert any("review_rules.py --task <TASK_ID>" in c for c in cmds)
    assert any("check_scope.py <TASK_ID> --reviewed" in c for c in cmds)


def test_every_skill_command_passes_the_guard(tmp_path: Path) -> None:
    """The orchestrator's own script never runs into the guardrails."""
    (tmp_path / "pipeline.config.json").write_text('{"devOrgAlias": "pipeline-dev"}', encoding="utf-8")
    subprocess.run(["git", "init", "-q", "-b", "pipeline/GAP-BR-07.2"], cwd=tmp_path, check=True)
    cmds = skill_commands()
    assert len(cmds) >= 10
    for cmd in cmds:
        concrete = (cmd.replace("<TASK_ID>", "GAP-BR-07.2").replace("<ORG>", "pipeline-dev").replace("<path>", "../gaps.json")
                    .replace("<Type:Name list>", "CustomField:Opportunity.Loss_Reason__c")
                    .replace("<title>", "[pipeline] GAP-BR-07.2: Loss reason values"))
        concrete = re.sub(r"<[^>]+>", "x", concrete)
        event = json.dumps({"tool_name": "Bash", "tool_input": {"command": concrete}})
        result = subprocess.run(
            [sys.executable, str(HOOK)], input=event, capture_output=True, text=True,
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(tmp_path)}, timeout=30,
        )
        assert result.returncode == 0, f"guard blocks the orchestrator: {concrete}\n{result.stderr}"


def test_skill_never_tells_the_orchestrator_to_do_human_steps() -> None:
    for cmd in skill_commands():
        for forbidden in (" confirm ", "deploy start", "org login", "pr merge", "push origin main", "--force"):
            assert forbidden not in f" {cmd} ", cmd


def test_skill_asks_before_publishing() -> None:
    _, body = frontmatter(SKILL)
    ask = body.index("Posso fazer o commit, enviar a branch e abrir o PR?")
    first_commit = next(i for i in (body.find("git commit"),) if i >= 0)
    assert ask < first_commit, "the human is asked before the first commit"
    assert "Wait for a clear yes" in body
    assert any("validate_run.py <TASK_ID>" in c for c in skill_commands())
    assert any(c.startswith("gh pr create --base main --head pipeline/<TASK_ID>") for c in skill_commands())


def test_planner_example_is_a_valid_plan() -> None:
    """The example the planner copies passes the same checks as a real plan."""
    import gaps_to_tasks as g2t

    _, body = frontmatter(AGENTS / "planner.md")
    example = json.loads(re.search(r"```json\n(.*?)```", body, flags=re.S).group(1))
    report = json.loads((ROOT / "tests" / "fixtures" / "gaps.sample.json").read_text(encoding="utf-8"))
    gap = next(g for g in report["gaps"] if g["check_id"] == example["task_id"].removeprefix("GAP-"))
    task = g2t.task_from_gap(gap, report, "0" * 64)
    assert check_scope.check_plan(example, task) == []
