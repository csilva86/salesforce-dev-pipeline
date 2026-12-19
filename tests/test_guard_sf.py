"""Gate 1: the guard blocks real deploys, data writes, anonymous Apex and any
org other than the dev org. Each case runs the real hook as Claude Code does:
a JSON event on stdin, exit code 0 (allow) or 2 (block)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

HOOK = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "guard_sf.py"
ALIAS = "pipeline-dev"


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    (tmp_path / "pipeline.config.json").write_text(json.dumps({"devOrgAlias": ALIAS}), encoding="utf-8")
    return tmp_path


def run_hook(project: Path, event: dict | str) -> subprocess.CompletedProcess:
    payload = event if isinstance(event, str) else json.dumps(event)
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project)}
    return subprocess.run(
        [sys.executable, str(HOOK)], input=payload, capture_output=True, text=True, env=env, timeout=30
    )


def bash(command: str) -> dict:
    return {"tool_name": "Bash", "tool_input": {"command": command}}


# --- shell commands ------------------------------------------------------------

ALLOWED_COMMANDS = [
    f"sf project deploy validate --source-dir force-app --target-org {ALIAS} --test-level RunSpecifiedTests --tests AccountServiceTest",
    f"sf project deploy validate -d force-app -o {ALIAS} -l RunLocalTests --json",
    f"sf project deploy validate --source-dir force-app --target-org={ALIAS} --test-level=RunLocalTests",
    f"sf project deploy report --job-id 0Af000000000001 --target-org {ALIAS}",
    f"sf apex run test --class-names AccountServiceTest --code-coverage --result-format json --target-org {ALIAS} --wait 10",
    f"sf apex get test --test-run-id 707000000000001 --target-org {ALIAS}",
    f'sf data query --query "SELECT Id, Name FROM Account LIMIT 5" --target-org {ALIAS}',
    f"sf sobject describe --sobject Account --target-org {ALIAS}",
    f"sf org list metadata --metadata-type ApexClass --target-org {ALIAS}",
    f"sf project retrieve start --metadata ApexClass:AccountService --target-org {ALIAS}",
    "sf org list",
    "sf apex generate class --name AccountService --output-dir force-app/main/default/classes",
    "sf lightning generate component --name accountCard --type lwc --output-dir force-app/main/default/lwc",
    "sf code-analyzer run --workspace force-app --severity-threshold 3 --view table",
    "sf code-analyzer run -w force-app -v table",
    "sf --version",
    "sf project deploy start --help",
    f"npx sf data query -q \"SELECT Id FROM Contact\" -o {ALIAS}",
    f"cd force-app && sf apex run test --tests A.b --target-org {ALIAS}",
    "python -m pytest -q",
    "npm run test:unit",
    "git status && git diff --stat",
    "cat sfdx-project.json",
    "ls force-app/main/default/classes",
    "curl -s https://example.com/status",
    "python scripts/gaps_to_tasks.py from-gaps ../OrgAssessment/reports/x/gaps.json --dry-run",
    "python scripts/gaps_to_tasks.py validate",
]

BLOCKED_COMMANDS = [
    # G2 - no real deploy
    (f"sf project deploy start --source-dir force-app --target-org {ALIAS}", "G2"),
    (f"sf project deploy quick --job-id 0Af000000000001 --target-org {ALIAS}", "G2"),
    (f"sf project deploy resume --job-id 0Af000000000001 --target-org {ALIAS}", "G2"),
    (f"sf project deploy validate --source-dir force-app --target-org {ALIAS}", "G2"),
    (f"sf project deploy validate -d force-app -o {ALIAS} -l NoTestRun", "G2"),
    (f"sf project deploy validate -d force-app -o {ALIAS} --test-level=NoTestRun", "G2"),
    (f"sf deploy metadata --target-org {ALIAS}", "allowlist"),
    ("sfdx force:source:deploy -p force-app", "sfdx"),
    ("sf force:source:deploy -p force-app", "force:"),
    # G3 - no data changes
    (f"sf data create record --sobject Account --values Name=X --target-org {ALIAS}", "G3"),
    (f"sf data update record --sobject Account --record-id 001 --values Name=Y --target-org {ALIAS}", "G3"),
    (f"sf data delete record --sobject Account --record-id 001 --target-org {ALIAS}", "G3"),
    (f"sf data import tree --files data.json --target-org {ALIAS}", "G3"),
    (f"sf data upsert bulk --sobject Account --file a.csv --external-id Id --target-org {ALIAS}", "G3"),
    (f"sf apex run --file scripts/fix.apex --target-org {ALIAS}", "G3"),
    (f"sf apex run --target-org {ALIAS}", "G3"),
    (f"sf project delete source --metadata ApexClass:X --target-org {ALIAS}", "G3"),
    (
        "curl -X POST https://acme.my.salesforce.com/services/data/v65.0/sobjects/Account "
        "-H 'Authorization: Bearer x' -d '{\"Name\":\"X\"}'",
        "G3",
    ),
    (
        "Invoke-RestMethod -Method Patch -Uri https://acme.my.salesforce.com/services/data/v65.0/sobjects/Account/001",
        "G3",
    ),
    # G1 - only the dev org, named explicitly
    ('sf data query --query "SELECT Id FROM Account" --target-org production', "G1"),
    ('sf data query --query "SELECT Id FROM Account"', "G1"),
    (f'sf data query -q "SELECT Id FROM Account" -o {ALIAS} -o prod', "G1"),
    (f"sf apex run test --tests A --target-org {ALIAS}-copy", "G1"),
    ("sf code-analyzer run --workspace force-app --target-org prod", "G1"),
    (f"SF_TARGET_ORG=prod sf data query -q \"SELECT Id FROM A\" -o {ALIAS}", "SF_TARGET_ORG"),
    ("sf config set target-org prod", "G1"),
    ("sf alias set pipeline-dev=prod@example.com", "G1"),
    (f"sf org list limits --target-dev-hub hub --target-org {ALIAS}", "dev hub"),
    # credentials and auth
    (f"sf org display --target-org {ALIAS}", "tokens"),
    ("sf org list auth", "auth"),
    ("sf org login web --alias pipeline-dev", "human"),
    ("sf org logout --target-org pipeline-dev --no-prompt", "human"),
    (f"sf org open --target-org {ALIAS}", "frontdoor"),
    ("sf api request rest /services/data/v65.0/limits", "Raw API"),
    ("sf plugins install some-plugin", "toolchain"),
    ("cat ~/.sf/sf.json", "G4"),
    ("type %USERPROFILE%\\.sfdx\\alias.json", "G4"),
    ("cat .env", "G4"),
    ("cat server.key", "G4"),
    # hidden invocations: fail closed
    ('bash -c "sf project deploy start -o pipeline-dev"', "cannot check"),
    ("echo $(sf org display)", "cannot check"),
    ("sf org list | xargs sf data delete", "cannot check"),
    (f"sf project deploy validate -d force-app -o {ALIAS} -l RunLocalTests && sf project deploy start -o {ALIAS}", "G2"),
    (f"sf apex run test -o {ALIAS} ; sf apex run -o {ALIAS}", "G3"),
    ('sf data query -q "SELECT Id FROM A', "unbalanced"),
    # G5 - only a person confirms a task
    ("python scripts/gaps_to_tasks.py confirm GAP-BR-06.1", "G5"),
    ("python scripts/gaps_to_tasks.py --out tasks confirm REQ-x", "G5"),
    ("py -3 scripts\\gaps_to_tasks.py confirm GAP-1", "G5"),
]


@pytest.mark.parametrize("command", ALLOWED_COMMANDS)
def test_allows(project: Path, command: str) -> None:
    result = run_hook(project, bash(command))
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("command,reason", BLOCKED_COMMANDS)
def test_blocks(project: Path, command: str, reason: str) -> None:
    result = run_hook(project, bash(command))
    assert result.returncode == 2, f"not blocked: {command}"
    assert "BLOCKED" in result.stderr
    assert reason.lower() in result.stderr.lower(), result.stderr


def test_powershell_tool_is_checked_too(project: Path) -> None:
    event = {"tool_name": "PowerShell", "tool_input": {"command": f"& sf project deploy start -o {ALIAS}"}}
    assert run_hook(project, event).returncode == 2


def test_org_commands_blocked_without_config(tmp_path: Path) -> None:
    result = run_hook(tmp_path, bash(f'sf data query -q "SELECT Id FROM A" -o {ALIAS}'))
    assert result.returncode == 2
    assert "pipeline.config.json" in result.stderr


def test_local_commands_work_without_config(tmp_path: Path) -> None:
    assert run_hook(tmp_path, bash("sf code-analyzer run -w force-app")).returncode == 0


# --- files -------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "force-app/main/default/classes/AccountService.cls",
        "tasks/GAP-BR-07.2.plan.json",
        "runs/GAP-BR-07.2/notes.md",
        "force-app/main/default/lwc/accountCard/accountCard.js",
    ],
)
def test_allows_writes_inside_repo(project: Path, path: str) -> None:
    event = {"tool_name": "Write", "tool_input": {"file_path": str(project / path), "content": "x"}}
    assert run_hook(project, event).returncode == 0


@pytest.mark.parametrize(
    "path,reason",
    [
        (".claude/settings.json", ".claude/"),
        (".claude/hooks/guard_sf.py", ".claude/"),
        (".github/workflows/ci.yml", ".github/"),
        ("pipeline.config.json", "target org"),
        ("../outside.txt", "outside"),
        ("force-app/../../escape.cls", "outside"),
        (".env", "G4"),
        ("certs/server.key", "G4"),
        ("scripts/check_scope.py", "only force-app/"),
        ("contracts/plan.schema.json", "only force-app/"),
        ("tests/test_guard_sf.py", "only force-app/"),
        ("README.md", "only force-app/"),
        ("package.json", "only force-app/"),
        (".", "only force-app/"),
    ],
)
def test_blocks_protected_writes(project: Path, path: str, reason: str) -> None:
    for tool in ("Write", "Edit", "MultiEdit"):
        result = run_hook(project, {"tool_name": tool, "tool_input": {"file_path": path}})
        assert result.returncode == 2, f"{tool} {path} not blocked"
        assert reason.lower() in result.stderr.lower()


def test_blocks_absolute_path_outside_repo(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    other = tmp_path_factory.mktemp("other") / "x.cls"
    result = run_hook(project, {"tool_name": "Edit", "tool_input": {"file_path": str(other)}})
    assert result.returncode == 2


@pytest.mark.parametrize("path", ["~/.sf/sf.json", "C:\\Users\\me\\.sfdx\\alias.json", ".env", "jwt/server.key"])
def test_blocks_reading_secrets(project: Path, path: str) -> None:
    assert run_hook(project, {"tool_name": "Read", "tool_input": {"file_path": path}}).returncode == 2


def test_allows_reading_code(project: Path) -> None:
    event = {"tool_name": "Read", "tool_input": {"file_path": "force-app/main/default/classes/A.cls"}}
    assert run_hook(project, event).returncode == 0


# --- MCP and input handling ---------------------------------------------------


@pytest.mark.parametrize(
    "tool,code",
    [
        ("mcp__salesforce__create_record", 2),
        ("mcp__salesforce__run_apex", 2),
        ("mcp__sf__deploy_metadata", 2),
        ("mcp__salesforce__run_soql_query", 0),
        ("mcp__github__create_pull_request", 0),
    ],
)
def test_mcp_tools(project: Path, tool: str, code: int) -> None:
    assert run_hook(project, {"tool_name": tool, "tool_input": {}}).returncode == code


@pytest.mark.parametrize("payload", ["not json", "[]", '{"tool_name": 3}', '{"tool_name": "Bash", "tool_input": {}}'])
def test_fails_closed_on_bad_input(project: Path, payload: str) -> None:
    assert run_hook(project, payload).returncode == 2


@pytest.mark.parametrize("alias", ["", "prod; rm -rf /", 42])
def test_bad_alias_in_config_blocks(tmp_path: Path, alias: object) -> None:
    (tmp_path / "pipeline.config.json").write_text(json.dumps({"devOrgAlias": alias}), encoding="utf-8")
    result = run_hook(tmp_path, bash(f'sf data query -q "SELECT Id FROM A" -o {alias}'))
    assert result.returncode == 2


def test_readme_examples_match_the_real_hook(project: Path) -> None:
    """The hook answers shown in README.md are the hook's real output."""
    readme = (HOOK.parents[2] / "README.md").read_text(encoding="utf-8")
    pairs = re.findall(r"^\$ (.+)\n(\[guard_sf\] BLOCKED: .+)$", readme, flags=re.M)
    assert len(pairs) >= 3
    for command, expected in pairs:
        result = run_hook(project, bash(command))
        assert result.returncode == 2
        assert result.stderr.strip() == expected


# --- git and gh (M4) ---------------------------------------------------------------


def on_branch(project: Path, branch: str) -> Path:
    subprocess.run(["git", "init", "-q", "-b", branch], cwd=project, check=True)
    return project


@pytest.mark.parametrize(
    "command",
    [
        "git status --porcelain",
        "git add force-app tasks/GAP-BR-07.2.json",
        'git commit -m "pipeline: GAP-BR-07.2"',
        "git push -u origin pipeline/GAP-BR-07.2",
        "GIT_TERMINAL_PROMPT=0 git push -u origin pipeline/GAP-BR-07.2",
        "git push origin pipeline/GAP-BR-07.2:pipeline/GAP-BR-07.2",
        "GIT_TERMINAL_PROMPT=0 git -c credential.interactive=never fetch origin",
        "git switch -c pipeline/GAP-BR-07.2 origin/main",
        "gh pr create --base main --head pipeline/GAP-BR-07.2 --title x --body-file tasks/GAP-BR-07.2.pr.md",
        "gh pr view --web",
        "gh pr checks",
        "gh auth status",
    ],
)
def test_git_and_gh_allowed_on_a_pipeline_branch(project: Path, command: str) -> None:
    on_branch(project, "pipeline/GAP-BR-07.2")
    result = run_hook(project, bash(command))
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "command,reason",
    [
        ("git push origin main", "only pipeline/*"),
        ("git push -u origin HEAD", "only pipeline/*"),
        ("git push origin pipeline/GAP-1:main", "only pipeline/*"),
        ("git push --force origin pipeline/GAP-BR-07.2", "force"),
        ("git push --force-with-lease origin pipeline/GAP-BR-07.2", "force"),
        ("git push origin --delete pipeline/GAP-BR-07.2", "force pushes, deletes"),
        ("git push", "exactly one branch"),
        ("git push upstream pipeline/GAP-BR-07.2", "exactly one branch"),
        ("git reset --hard origin/main", "git reset"),
        ("git rebase main", "git rebase"),
        ("git merge pipeline/GAP-BR-07.2", "git merge"),
        ("git config core.hooksPath /tmp", "git config"),
        ("git -c core.hooksPath=/tmp commit -m x", "redirect hooks"),
        ("git -C ../other commit -m x", "no -C"),
        ("git branch -D main", "main is protected"),
        ("GIT_DIR=/tmp/x git status", "GIT_DIR"),
        ("gh pr merge 3 --squash", "Merging is the human's"),
        ("gh api repos/x/y/pulls/3/merge -X PUT", "gh api"),
        ("gh repo edit --default-branch x", "gh repo"),
        ("gh pr create --base main --title x --body y", "--head pipeline/"),
        ("gh pr create --base dev --head pipeline/GAP-1 --title x --body y", "--base main"),
    ],
)
def test_git_and_gh_blocked(project: Path, command: str, reason: str) -> None:
    on_branch(project, "pipeline/GAP-BR-07.2")
    result = run_hook(project, bash(command))
    assert result.returncode == 2, f"not blocked: {command}"
    assert reason.lower() in result.stderr.lower(), result.stderr


@pytest.mark.parametrize("branch", ["main", "m4-validation", "feature/x"])
def test_commits_only_on_pipeline_branches(project: Path, branch: str) -> None:
    on_branch(project, branch)
    result = run_hook(project, bash('git commit -m "x"'))
    assert result.returncode == 2 and "pipeline/*" in result.stderr


def test_commit_outside_a_repository_is_blocked(project: Path) -> None:
    assert run_hook(project, bash('git commit -m "x"')).returncode == 2


# --- Windows: accented paths and the ANSI code page (found in the first real M4 run) ---------


@pytest.fixture()
def accented(tmp_path: Path) -> Path:
    root = tmp_path / "Área de Trabalho" / "Página Empresa" / "repo"
    root.mkdir(parents=True)
    (root / "pipeline.config.json").write_text(json.dumps({"devOrgAlias": ALIAS}), encoding="utf-8")
    return root


def run_hook_windows(project: Path, event: dict) -> subprocess.CompletedProcess:
    """Claude Code sends UTF-8 bytes; a Windows Python reads stdin as cp1252 unless told otherwise."""
    env = {**os.environ, "CLAUDE_PROJECT_DIR": str(project), "PYTHONIOENCODING": "cp1252"}
    payload = json.dumps(event, ensure_ascii=False).encode("utf-8")
    return subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, env=env, timeout=30)


@pytest.mark.parametrize("rel", ["runs/REQ-x/requirement.json", "tasks/REQ-x.json",
                                 "force-app/main/default/classes/Ação.cls"])
def test_writes_inside_an_accented_repository(accented: Path, rel: str) -> None:
    result = run_hook_windows(accented, {"tool_name": "Write", "tool_input": {"file_path": str(accented / rel)}})
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")


@pytest.mark.parametrize("rel,reason", [(".claude/settings.json", ".claude/"), ("../fora.txt", "outside"),
                                        ("README.md", "only force-app/")])
def test_protection_holds_in_an_accented_repository(accented: Path, rel: str, reason: str) -> None:
    result = run_hook_windows(accented, {"tool_name": "Write", "tool_input": {"file_path": str(accented / rel)}})
    assert result.returncode == 2
    assert reason in result.stderr.decode("utf-8")


def test_block_messages_with_accents_are_readable(accented: Path) -> None:
    outside = accented.parent / "Ação.txt"
    result = run_hook_windows(accented, {"tool_name": "Write", "tool_input": {"file_path": str(outside)}})
    assert result.returncode == 2
    assert "Ação.txt" in result.stderr.decode("utf-8")


# --- quotes: separators inside quotes do not split commands ---------------------------------------


@pytest.mark.parametrize(
    "command",
    [
        'grep -nE "stdin|decode|encoding;x" .claude/hooks/guard_sf.py',
        "python -c \"import sys; print(sys.stdin.encoding)\"",
        "grep -n 'a|b' x.py | head -5; cat y",
        "git log --format='%h | %s' -3",
    ],
)
def test_quoted_separators_are_text(project: Path, command: str) -> None:
    result = run_hook(project, bash(command))
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    "command",
    [
        'echo "x; sf project deploy start -o pipeline-dev"',
        "echo 'a' ; sf project deploy start -o pipeline-dev",
        'grep "x" y | sf data delete record -o pipeline-dev',
    ],
)
def test_quotes_do_not_hide_sf(project: Path, command: str) -> None:
    assert run_hook(project, bash(command)).returncode == 2


def test_split_segments() -> None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("guard", HOOK)
    guard = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    assert guard.split_segments('a "b;c" && d | e; f') == ['a "b;c" ', " d ", " e", " f"]
    assert guard.split_segments("x 'unclosed ; y") == ["x 'unclosed ; y"]


@pytest.mark.parametrize("command", ["python scripts/gaps_to_tasks.py reopen REQ-x",
                                     "python scripts/gaps_to_tasks.py --out tasks reopen GAP-1"])
def test_agents_cannot_reopen_tasks(project: Path, command: str) -> None:
    result = run_hook(project, bash(command))
    assert result.returncode == 2 and "G5" in result.stderr


def test_reflog_is_read_only(project: Path) -> None:
    assert run_hook(project, bash("git reflog -8")).returncode == 0
