#!/usr/bin/env python3
"""Hold a pipeline run to its task and plan (guardrails G4 and G5).

    python scripts/check_scope.py <TASK_ID> [--base origin/main]
    python scripts/check_scope.py <TASK_ID> --plan-only     # before the developers start
    python scripts/check_scope.py <TASK_ID> --reviewed      # and the reviewer approved (gate for M4)

Checks, and exits 1 on any problem:

  1. the task exists, matches the contract, is `ready` and is code or metadata;
  2. tasks/<TASK_ID>.plan.json matches contracts/plan.schema.json, belongs to
     the task, gives every file to an agent allowed to write that kind of
     file, and verifies every acceptance criterion;
  3. every file changed since --base (committed, staged, unstaged or
     untracked) is either under tasks/ or a file of the plan (or its
     -meta.xml companion). Anything else is outside the run's lane;
  4. every file the plan creates exists, and every file it modifies changed;
  5. with --reviewed: tasks/<TASK_ID>.review.json matches the review contract,
     its last round approves within the allowed number of rounds, and
     review_rules.py finds no blocker in the plan's Apex files right now.

The guard hook blocks most writes outside force-app/, tasks/ and runs/;
this script catches what a hook cannot see (shell redirections, a file the
plan did not ask for, a profile edited "while at it").
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import gaps_to_tasks as g2t  # noqa: E402

PLAN_SCHEMA = ROOT / "contracts" / "plan.schema.json"
REVIEW_SCHEMA = ROOT / "contracts" / "review.schema.json"
SRC = "force-app/main/default/"
NAME = r"[A-Za-z][A-Za-z0-9_]{0,79}"

# Which files each agent may write, relative to force-app/main/default/.
AGENT_PATHS: dict[str, list[str]] = {
    "dev-apex": [
        rf"classes/(?!{NAME}Test\.cls$){NAME}\.cls",
        rf"triggers/{NAME}\.trigger",
    ],
    "dev-tests": [
        rf"classes/{NAME}Test\.cls",
        r"lwc/[a-z][A-Za-z0-9]*/__tests__/[A-Za-z0-9_.-]+\.test\.js",
    ],
    "dev-lwc": [
        r"lwc/[a-z][A-Za-z0-9]*/[A-Za-z0-9_.-]+\.(?:js|html|css|svg)",
    ],
    "dev-metadata": [
        rf"objects/{NAME}/{NAME}\.object-meta\.xml",
        rf"objects/{NAME}/(?:fields|validationRules|recordTypes|listViews|compactLayouts|businessProcesses)/"
        rf"{NAME}\.(?:field|validationRule|recordType|listView|compactLayout|businessProcess)-meta\.xml",
        rf"permissionsets/{NAME}\.permissionset-meta\.xml",
        rf"globalValueSets/{NAME}\.globalValueSet-meta\.xml",
        rf"standardValueSets/{NAME}\.standardValueSet-meta\.xml",
        rf"customMetadata/{NAME}\.{NAME}\.md-meta\.xml",
    ],
}
META_SUFFIX = "-meta.xml"


def agent_for(path: str) -> list[str]:
    """Agents allowed to write this force-app path (usually exactly one)."""
    if not path.startswith(SRC):
        return []
    rel = path[len(SRC):]
    return [a for a, patterns in AGENT_PATHS.items() if any(re.fullmatch(p, rel) for p in patterns)]


# --------------------------------------------------------------------- loading


def _load_json(path: Path, what: str, problems: list[str]):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        problems.append(f"{what} not found: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    except ValueError as exc:
        problems.append(f"{what} is not valid JSON: {exc}")
    return None


def check_task(task: dict, task_id: str) -> list[str]:
    problems = [f"task: {e}" for e in g2t.validation_errors(task)]
    if task.get("id") != task_id:
        problems.append(f"task: id {task.get('id')!r} does not match {task_id}")
    if task.get("status") != "ready":
        problems.append(
            f"task: status is {task.get('status')!r}; agents only work on 'ready' tasks (G5). "
            "A person confirms it with `python scripts/gaps_to_tasks.py confirm`."
        )
    if task.get("kind") not in ("code", "metadata"):
        problems.append(f"task: kind {task.get('kind')!r} is not built by the pipeline")
    if task.get("status") == "ready":
        recorded = (task.get("triage") or {}).get("content_sha256")
        if not recorded:
            problems.append("task: no content fingerprint; a person runs `gaps_to_tasks.py reopen` and `confirm`")
        elif recorded != g2t.content_sha256(task):
            problems.append(
                "task: changed after it was confirmed (title, rule, kind, acceptance or exceptions). "
                "A person runs `python scripts/gaps_to_tasks.py reopen <id>`, checks it and confirms it again."
            )
    return problems


CLOSED_LOOP_PREFIX = "Org Assessment check "


def is_closed_loop(criterion: str) -> bool:
    return criterion.startswith(CLOSED_LOOP_PREFIX) and "reports met" in criterion


def check_plan(plan: dict, task: dict) -> list[str]:
    schema = json.loads(PLAN_SCHEMA.read_text(encoding="utf-8"))
    v = Draft202012Validator(schema)
    problems = [
        f"plan: {'/'.join(map(str, e.absolute_path)) or '(plan)'}: {e.message}"
        for e in sorted(v.iter_errors(plan), key=lambda e: list(map(str, e.absolute_path)))
    ]
    if problems:
        return problems

    if plan["task_id"] != task.get("id"):
        problems.append(f"plan: task_id {plan['task_id']} does not match the task {task.get('id')}")

    paths = [f["path"] for f in plan["files"]]
    for dup in sorted({p for p in paths if paths.count(p) > 1}):
        problems.append(f"plan: {dup} is listed twice")
    for f in plan["files"]:
        allowed = agent_for(f["path"])
        if not allowed:
            problems.append(f"plan: no agent may write {f['path']} (profiles, flows and other types are out of scope)")
        elif f["agent"] not in allowed:
            problems.append(f"plan: {f['path']} belongs to {', '.join(allowed)}, not {f['agent']}")

    n = len(task.get("acceptance") or [])
    covered = {e["criterion"] for e in plan["verification"]}
    for c in sorted(covered - set(range(1, n + 1))):
        problems.append(f"plan: criterion {c} does not exist (the task has {n})")
    for c in sorted(set(range(1, n + 1)) - covered):
        problems.append(f"plan: acceptance criterion {c} has no verification: {task['acceptance'][c - 1]!r}")
    # The closed loop is a criterion that *is* the re-assessment ("Org Assessment check X reports met ...").
    # Gap tasks end with one; written requirements usually have none, and then every criterion needs a test.
    closed = {i for i, a in enumerate(task.get("acceptance") or [], start=1) if is_closed_loop(a)}
    for c in sorted(closed):
        if not any(e["criterion"] == c and e["verified_by"] == "org-assessment" for e in plan["verification"]):
            problems.append(f"plan: criterion {c} is the closed loop and must be verified by org-assessment")
    for e in plan["verification"]:
        if e["verified_by"] == "org-assessment" and e["criterion"] not in closed:
            problems.append(f"plan: criterion {e['criterion']} needs a test, not only the re-assessment")

    test_files = {Path(p).stem for p in paths if p.endswith("Test.cls")}
    for e in plan["verification"]:
        if e["verified_by"] == "apex-test":
            cls = e["reference"].split(".")[0]
            if cls not in plan["test_classes"]:
                problems.append(f"plan: {e['reference']} uses {cls}, which is not in test_classes")
            if cls not in test_files:
                problems.append(f"plan: {cls} is not a file of the plan")
    for cls in plan["test_classes"]:
        if cls not in test_files:
            problems.append(f"plan: test class {cls} has no file in the plan")
    if any(f["agent"] == "dev-apex" for f in plan["files"]) and not plan["test_classes"]:
        problems.append("plan: Apex code without Apex tests")
    return problems


# --------------------------------------------------------------------- git


def _git(root: Path, *args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {out.stderr.strip()}")
    return [line for line in out.stdout.splitlines() if line.strip()]


def changed_files(root: Path, base: str) -> list[str]:
    """Files that differ from `base`: committed, staged, unstaged and untracked."""
    _git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    tracked = _git(root, "diff", "--name-only", "--no-renames", base)
    untracked = _git(root, "ls-files", "--others", "--exclude-standard")
    return sorted(set(tracked) | set(untracked))


def check_changes(changed: list[str], plan: dict, root: Path) -> list[str]:
    planned = {f["path"]: f for f in plan["files"]}
    retrieved = set(plan.get("retrieved") or [])
    problems = []
    for path in changed:
        if path.startswith("tasks/"):
            continue
        base = path[: -len(META_SUFFIX)] if path.endswith(META_SUFFIX) else None
        if path in planned or (base and base in planned):
            continue
        if path in retrieved or (base and base in retrieved):
            continue
        if path.startswith(SRC):
            problems.append(f"changed but not in the plan: {path}")
        else:
            problems.append(f"changed outside the pipeline's lane (force-app/ and tasks/ only): {path}")
    changed_set = set(changed)
    for path, f in planned.items():
        if f["action"] == "create" and not (root / path).is_file():
            problems.append(f"planned but not written: {path}")
        if f["action"] == "modify" and path not in changed_set:
            problems.append(f"planned change not made: {path}")
    return problems


# --------------------------------------------------------------------- review gate


def review_rounds_allowed(root: Path) -> int:
    try:
        rounds = json.loads((root / "pipeline.config.json").read_text(encoding="utf-8"))["reviewRounds"]
        return int(rounds) + 1  # n rounds of changes, then the approving round
    except (OSError, ValueError, KeyError, TypeError):
        return 3


def check_review(root: Path, task_id: str, plan: dict) -> list[str]:
    import review_rules

    problems: list[str] = []
    review = _load_json(root / "tasks" / f"{task_id}.review.json", "review", problems)
    if review is None:
        return problems
    v = Draft202012Validator(json.loads(REVIEW_SCHEMA.read_text(encoding="utf-8")))
    errors = [f"review: {'/'.join(map(str, e.absolute_path)) or '(review)'}: {e.message}"
              for e in sorted(v.iter_errors(review), key=lambda e: list(map(str, e.absolute_path)))]
    if errors:
        return errors
    if review["task_id"] != task_id:
        problems.append(f"review: task_id {review['task_id']} does not match {task_id}")
    numbers = [r["round"] for r in review["rounds"]]
    if numbers != list(range(1, len(numbers) + 1)):
        problems.append(f"review: rounds must be numbered 1..n in order (got {numbers})")
    allowed = review_rounds_allowed(root)
    if len(numbers) > allowed:
        problems.append(f"review: {len(numbers)} rounds, more than the {allowed} allowed")
    last = review["rounds"][-1]
    if last["verdict"] != "approve":
        problems.append(f"review: the last round ({last['round']}) asks for changes; the reviewer has not approved")
    files = [root / f["path"] for f in plan["files"] if f["path"].endswith((".cls", ".trigger"))]
    task = _load_json(root / "tasks" / f"{task_id}.json", "task", problems) or {}
    blockers = [f for f in review_rules.run(files, exceptions=task.get("exceptions")) if f.severity == "blocker"]
    for b in blockers:
        problems.append(f"review_rules: {b.rule} {b.file}:{b.line} {b.message}")
    return problems


# --------------------------------------------------------------------- entry points


def check(root: Path, task_id: str, base: str, plan_only: bool = False, reviewed: bool = False) -> list[str]:
    problems: list[str] = []
    task = _load_json(root / "tasks" / f"{task_id}.json", "task", problems)
    plan = _load_json(root / "tasks" / f"{task_id}.plan.json", "plan", problems)
    if task is None:
        return problems
    problems += check_task(task, task_id)
    if plan is None:
        return problems
    plan_problems = check_plan(plan, task)
    problems += plan_problems
    if plan_problems or plan_only:
        return problems
    try:
        changed = changed_files(root, base)
    except RuntimeError as exc:
        return problems + [str(exc)]
    problems += check_changes(changed, plan, root)
    if reviewed:
        problems += check_review(root, task_id, plan)
    return problems



def utf8_output() -> None:
    """Windows pipes default to the ANSI code page; print UTF-8 so names like 'Área' or '→' never crash."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

def main(argv: list[str] | None = None) -> int:
    utf8_output()
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("task_id")
    p.add_argument("--base", default="origin/main", help="git ref the run started from (default: origin/main)")
    p.add_argument("--plan-only", action="store_true", help="check the task and the plan, not the changes")
    p.add_argument("--reviewed", action="store_true", help="also require an approving review")
    args = p.parse_args(argv)
    if args.plan_only and args.reviewed:
        p.error("--plan-only and --reviewed exclude each other")
    problems = check(ROOT, args.task_id, args.base, args.plan_only, args.reviewed)
    if problems:
        print(f"{args.task_id}: {len(problems)} problem(s)")
        for prob in problems:
            print(f"  - {prob}")
        return 1
    if args.plan_only:
        print(f"{args.task_id}: plan valid (task ready, files assigned to the right agents, every criterion verified).")
    elif args.reviewed:
        print(f"{args.task_id}: in scope and approved by the reviewer: ready for validation.")
    else:
        print(f"{args.task_id}: in scope (task ready, plan valid, every change planned).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
