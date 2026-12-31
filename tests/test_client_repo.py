"""A client's construction repository (scripts/client_repo.py, G9)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import client_repo  # noqa: E402


def git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def write(root: Path, rel: str, text: str = "x\n") -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(text, encoding="utf-8")


@pytest.fixture()
def engine(tmp_path: Path) -> Path:
    """A tagged pipeline with demo work in tasks/, runs/ and force-app."""
    root = tmp_path / "engine"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.email", "t@example.com")
    git(root, "config", "user.name", "t")
    write(root, "pipeline.config.json", json.dumps({"devOrgAlias": "pipeline-dev", "extraOrgAliases": ["agentforce-dev"],
                                                    "minCoveragePerClass": 85, "reviewRounds": 2}))
    for rel in ("scripts/validate_run.py", ".claude/hooks/guard_sf.py", "contracts/task.schema.json",
                "tasks/.gitkeep", "tasks/GAP-BR-01.1.json", "force-app/main/default/classes/.gitkeep",
                "force-app/main/default/classes/Demo.cls", "force-app/main/default/lwc/.gitkeep", "sfdx-project.json"):
        write(root, rel)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "engine")
    git(root, "tag", "v1.0.0")
    return root


def test_a_client_repository_is_the_engine_without_demo_work(engine, tmp_path):
    target = tmp_path / "clientes" / "acme" / "construcao"
    r = client_repo.init(target, "acme-uat", engine=engine)
    assert r["tag"] == "v1.0.0" and r["left_out"] == 2
    assert (target / "scripts" / "validate_run.py").exists() and (target / ".claude" / "hooks" / "guard_sf.py").exists()
    assert not (target / "tasks" / "GAP-BR-01.1.json").exists()
    assert not (target / "force-app" / "main" / "default" / "classes" / "Demo.cls").exists()
    assert (target / "force-app" / "main" / "default" / "classes" / ".gitkeep").exists()
    cfg = json.loads((target / "pipeline.config.json").read_text(encoding="utf-8"))
    assert cfg["devOrgAlias"] == "acme-uat" and cfg["extraOrgAliases"] == []
    assert cfg["engine"]["tag"] == "v1.0.0" and cfg["minCoveragePerClass"] == 85
    assert "Keep this repository private" in (target / "CLIENT.md").read_text(encoding="utf-8")


def test_only_from_a_tag_and_a_clean_tree(engine, tmp_path):
    write(engine, "scripts/validate_run.py", "changed\n")
    with pytest.raises(client_repo.RepoError, match="local changes"):
        client_repo.init(tmp_path / "a", "acme-uat", engine=engine)
    git(engine, "commit", "-q", "-am", "after the tag")
    with pytest.raises(client_repo.RepoError, match="release tag"):
        client_repo.init(tmp_path / "a", "acme-uat", engine=engine)


@pytest.mark.parametrize("alias", ["", "acme uat", "acme;rm"])
def test_the_alias_is_plain(engine, tmp_path, alias):
    with pytest.raises(client_repo.RepoError, match="plain org alias"):
        client_repo.init(tmp_path / "a", alias, engine=engine)


def test_never_inside_another_repository_or_over_files(engine, tmp_path):
    with pytest.raises(client_repo.RepoError, match="inside the pipeline"):
        client_repo.init(engine / "client", "acme-uat", engine=engine)
    other = tmp_path / "other"
    (other / ".git").mkdir(parents=True)
    with pytest.raises(client_repo.RepoError, match="inside the git repository"):
        client_repo.init(other / "construcao", "acme-uat", engine=engine)
    busy = tmp_path / "busy"
    write(busy, "keep.txt")
    with pytest.raises(client_repo.RepoError, match="not empty"):
        client_repo.init(busy, "acme-uat", engine=engine)
    assert (busy / "keep.txt").exists()


def test_agents_cannot_create_one():
    import os

    event = {"tool_name": "Bash", "tool_input": {"command": "python scripts/client_repo.py init ../c --alias x"}}
    res = subprocess.run([sys.executable, str(ROOT / ".claude" / "hooks" / "guard_sf.py")],
                         input=json.dumps(event).encode(), capture_output=True,
                         env={**os.environ, "CLAUDE_PROJECT_DIR": str(ROOT)})
    assert res.returncode == 2 and "G9" in res.stderr.decode()
