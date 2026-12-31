#!/usr/bin/env python3
"""A client's construction repository: the pipeline at a release tag, with no demo content (G9).

    python scripts/client_repo.py init <folder> --alias <client org alias>

Human only (the hook blocks it for agents). Run it in this repository, checked out at a
release tag (`git checkout v1.0.0`) with no local changes. It copies every tracked file of the
pipeline into <folder>, except the demo work (tasks, runs and the Salesforce source under
force-app/main/default, whose folders stay empty), and writes pipeline.config.json for the
client:

    devOrgAlias       the client's org (a sandbox: scripts/check_org.py refuses production)
    extraOrgAliases   none
    engine            this repository, the tag and the commit it came from

<folder> is usually the client's `construcao/` folder of salesforce-delivery. Then the human
turns it into the client's PRIVATE repository (gh repo create ... --private), so tasks, plans,
reviews, validations and pull requests stay out of the public pipeline.

Exit codes: 0 created, 1 refused.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ALIAS = re.compile(r"^[A-Za-z0-9_.-]+$")
DEMO = (re.compile(r"^tasks/(?!\.gitkeep$)"), re.compile(r"^runs/"),
        re.compile(r"^force-app/main/default/[^/]+/(?!\.gitkeep$)"))
ENGINE_REPO = "https://github.com/csilva86/salesforce-dev-pipeline"

CLIENT_NOTE = """# Construction repository

This is a client's private construction repository, made by
`scripts/client_repo.py init` from the [Salesforce Dev Pipeline]({repo}) at `{tag}`
(commit `{commit}`). It is the pipeline itself with no demo content: the client's tasks, plans,
reviews, validations, source and pull requests live here, never in the public repository.

- Org: `{alias}` (`pipeline.config.json`). Run `python scripts/check_org.py` before the first
  validation: the pipeline refuses production.
- Upgrading the engine: a newer tag of the pipeline, merged here through a pull request.
- Keep this repository private.
"""


class RepoError(Exception):
    pass


def git(root: Path, *args: str) -> str:
    res = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, encoding="utf-8")
    if res.returncode != 0:
        raise RepoError(f"git {' '.join(args)}: {res.stderr.strip() or res.stdout.strip()}")
    return res.stdout.strip()


def inside_git(path: Path) -> Path | None:
    for p in [path, *path.parents]:
        if (p / ".git").exists():
            return p
    return None


def is_demo(rel: str) -> bool:
    return any(rx.match(rel) for rx in DEMO)


def init(target: Path, alias: str, engine: Path = ROOT) -> dict:
    if not ALIAS.match(alias or ""):
        raise RepoError(f"'{alias}' is not a plain org alias.")
    if git(engine, "status", "--porcelain"):
        raise RepoError("this repository has local changes; commit or stash them first.")
    try:
        tag = git(engine, "describe", "--exact-match", "--tags", "HEAD")
    except RepoError:
        raise RepoError("check out a release tag first (for example `git checkout v1.0.0`): a client "
                        "repository starts from a tagged engine.") from None
    commit = git(engine, "rev-parse", "--short", "HEAD")
    target = target.expanduser().resolve()
    try:
        target.relative_to(engine.resolve())
        raise RepoError("the client repository cannot be inside the pipeline repository.")
    except ValueError:
        pass
    if target.exists() and any(target.iterdir()):
        raise RepoError(f"{target} is not empty; nothing was changed.")
    repo = inside_git(target.parent)
    if repo is not None:
        raise RepoError(f"{target} is inside the git repository {repo}; a client repository stands alone.")
    files = [f for f in git(engine, "ls-files", "-z").split("\0") if f]
    kept = [f for f in files if not is_demo(f)]
    target.mkdir(parents=True, exist_ok=True)
    for rel in kept:
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(engine / rel, dst)
    for folder in ("tasks", "runs"):
        (target / folder).mkdir(exist_ok=True)
    (target / "tasks" / ".gitkeep").touch()
    cfg = json.loads((engine / "pipeline.config.json").read_text(encoding="utf-8"))
    client_cfg = {"devOrgAlias": alias, "extraOrgAliases": [],
                  "minCoveragePerClass": cfg.get("minCoveragePerClass", 85),
                  "reviewRounds": cfg.get("reviewRounds", 2),
                  "engine": {"repo": ENGINE_REPO, "tag": tag, "commit": commit}}
    (target / "pipeline.config.json").write_text(json.dumps(client_cfg, indent=2) + "\n", encoding="utf-8")
    (target / "CLIENT.md").write_text(CLIENT_NOTE.format(repo=ENGINE_REPO, tag=tag, commit=commit, alias=alias),
                                      encoding="utf-8")
    return {"target": str(target), "tag": tag, "commit": commit, "copied": len(kept),
            "left_out": len(files) - len(kept)}


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init")
    i.add_argument("folder")
    i.add_argument("--alias", required=True)
    args = parser.parse_args(argv)
    try:
        r = init(Path(args.folder), args.alias)
    except RepoError as exc:
        print(f"[client_repo] {exc}", file=sys.stderr)
        return 1
    print(f"Created {r['target']} from the pipeline at {r['tag']} ({r['commit']}): {r['copied']} files, "
          f"{r['left_out']} demo files left out.")
    print("Next, in that folder:\n"
          "  git init -b main\n"
          "  git add -A\n"
          "  git commit -m \"Construction repository from the pipeline " + r["tag"] + "\"\n"
          "  gh repo create <owner>/<client>-construcao --private --source . --push\n"
          "  python scripts/check_org.py")
    return 0


if __name__ == "__main__":
    sys.exit(main())
