#!/usr/bin/env python3
"""Write the pull request text for one validated pipeline run (M4).

    python scripts/pr_body.py <TASK_ID>     # writes tasks/<TASK_ID>.pr.md, prints the PR title

Refuses unless the run is in scope, the reviewer approved, and
tasks/<TASK_ID>.validation.json says the check-only validation passed.
The body carries the evidence a person needs to decide the merge: what
changed and why, the test that proves each acceptance criterion, the review,
the validation and coverage, and what the human does after the merge.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_scope  # noqa: E402


class BodyError(Exception):
    pass


def _load(root: Path, name: str) -> dict:
    path = root / "tasks" / name
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise BodyError(f"tasks/{name} not found") from None


def _cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def title(task: dict) -> str:
    t = f"[pipeline] {task['id']}: {task['title'].rstrip('.')}"
    return t if len(t) <= 120 else t[:119] + "…"


def build(root: Path, task_id: str, base: str = "origin/main") -> tuple[str, str]:
    problems = check_scope.check(root, task_id, base, reviewed=True)
    if problems:
        raise BodyError("check_scope --reviewed failed:\n  " + "\n  ".join(problems))
    task = _load(root, f"{task_id}.json")
    plan = _load(root, f"{task_id}.plan.json")
    review = _load(root, f"{task_id}.review.json")
    val = _load(root, f"{task_id}.validation.json")
    if val.get("task_id") != task_id or val.get("status") != "passed":
        raise BodyError(f"validation has not passed for {task_id} (status {val.get('status')!r})")

    last = review["rounds"][-1]
    results = {c["criterion"]: c for c in val.get("criteria", [])}
    origin = task["origin"]
    lines: list[str] = []
    add = lines.append

    add("## What and why\n")
    add(f"**Business rule:** {task['business_rule']}\n")
    if task["source"] == "org-assessment":
        add(f"Source: Org Assessment check `{origin['check_id']}` (rule `{origin['business_rule_id']}`, "
            f"gap `{origin['gap_status']}`) · severity **{task['severity']}** · kind **{task['kind']}**\n")
    else:
        add(f"Source: written requirement, confirmed by a person on {task['triage'].get('confirmed_at', '?')} · "
            f"severity **{task['severity']}** · kind **{task['kind']}**\n")
    add(f"{plan['summary']}\n")
    add(f"<details><summary>Approach</summary>\n\n{plan['approach']}\n\n</details>\n")

    add("## Acceptance criteria and proof\n")
    add("| # | Criterion | Verified by | Result |")
    add("|---|---|---|---|")
    for i, criterion in enumerate(task["acceptance"], start=1):
        for e in [e for e in plan["verification"] if e["criterion"] == i]:
            if e["verified_by"] == "org-assessment":
                result = "after deploy: re-run the assessment"
            elif e["verified_by"] == "apex-test":
                r = results.get(i, {}).get("result", "not-run")
                result = "✅ passed" if r == "passed" else f"❌ {r}"
            else:
                result = "CI (Jest)"
            add(f"| {i} | {_cell(criterion)} | `{_cell(e['reference'])}` | {result} |")
    add("")

    add("## Files\n")
    add("| File | Agent | Action | Purpose |")
    add("|---|---|---|---|")
    for f in plan["files"]:
        add(f"| `{f['path'].removeprefix('force-app/main/default/')}` | {f['agent']} | {f['action']} | {_cell(f['purpose'])} |")
    if plan.get("retrieved"):
        add("\nRetrieved from `" + val["target_org"] + "` as the starting point: "
            + ", ".join(f"`{p.removeprefix('force-app/main/default/')}`" for p in plan["retrieved"]))
    add("")

    add("## Review\n")
    add(f"Independent reviewer: **{last['verdict']}** after {len(review['rounds'])} round(s). {last['summary']}\n")
    minors = [f for f in last["findings"] if f["severity"] == "minor"]
    if minors:
        add("Open minor notes:")
        for f in minors:
            add(f"- `{f['file']}`: {f['message']}")
        add("")
    if task.get("exceptions"):
        add("**Accepted exceptions** (agreed by a person in the task):")
        for e in task["exceptions"]:
            add(f"- `{e['rule']}` in `{e['scope']}`: {e['reason']}")
        add("")
    if plan.get("risks"):
        add("Risks the planner noted:")
        for r in plan["risks"]:
            add(f"- {r}")
        add("")

    add(f"## Check-only validation in `{val['target_org']}`\n")
    add(f"Job `{val['job_id']}` · {val['deploy_status']} · {val['tests_run']} test(s) run · nothing was deployed.\n")
    if val.get("coverage"):
        add("| Class | Coverage | Floor |")
        add("|---|---|---|")
        for c in val["coverage"]:
            add(f"| `{c['name']}` | {c['percent']}% | {c['floor']}% |")
        add("")
    add(f"<details><summary>Command</summary>\n\n```\n{val['command']}\n```\n\n</details>\n")

    add("## After the merge (a person does this)\n")
    files = " ".join(f"--source-dir {f['path']}" for f in plan["files"])
    tests = " ".join(f"--tests {t}" for t in plan.get("test_classes", []))
    level = f"--test-level RunSpecifiedTests {tests}" if tests else "--test-level RunLocalTests"
    add("1. Deploy from `main` to the org you choose, with the same tests:")
    add(f"   ```\n   sf project deploy start {files} {level} --target-org <your-org>\n   ```")
    if task["source"] == "org-assessment":
        add(f"2. Close the loop in the Org Assessment repository: run `/run-assessment` with the requirements "
            f"of project `{origin.get('project')}` on that org. Check `{origin['check_id']}` must come back **met**.")
        add(f"3. Record it here: `python scripts/close_loop.py {task_id} <path to the new results.json>` "
            f"and commit `tasks/{task_id}.closed.json`.")
    add("")

    add("---")
    add(f"Opened by the `/develop` pipeline. Guardrails: only `{val['target_org']}` was touched, check-only; "
        "no data changed; agents wrote only the files above. Evidence: "
        f"`tasks/{task_id}.json`, `.plan.json`, `.review.json`, `.validation.json`.")
    body = "\n".join(lines) + "\n"
    return title(task), body



def utf8_output() -> None:
    """Windows pipes default to the ANSI code page; print UTF-8 so names like 'Área' or '→' never crash."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

def main(argv: list[str] | None = None) -> int:
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("task_id")
    ap.add_argument("--base", default="origin/main")
    args = ap.parse_args(argv)
    try:
        t, body = build(ROOT, args.task_id, args.base)
    except BodyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = ROOT / "tasks" / f"{args.task_id}.pr.md"
    out.write_text(body, encoding="utf-8", newline="\n")
    print(t)
    return 0


if __name__ == "__main__":
    sys.exit(main())
