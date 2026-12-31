#!/usr/bin/env python3
"""Check-only validation of one pipeline run in the dev org (M4, guardrails G1, G2 and G6).

    python scripts/validate_run.py <TASK_ID>
    python scripts/validate_run.py <TASK_ID> --from-json <sf-output.json>   # parse a saved result

Steps:
  1. `check_scope.py <TASK_ID> --reviewed` must pass (scope, plan, approving review).
  2. Runs `sf project deploy validate` with the plan's files only,
     `--test-level RunSpecifiedTests --tests <the plan's test classes>` (RunLocalTests when
     the plan has none) and `--target-org` = the task's target_org (default devOrgAlias). Every `sf` command is checked by
     the guard hook's own function before it runs, so this script cannot do anything the
     hook would block.
  3. On failure, `sf project deploy validate --json` reports only the job id; the details
     come from `sf project deploy report --job-id <id>`.
  4. Writes tasks/<TASK_ID>.validation.json: deploy and test status, the result of each
     test the plan maps to a criterion, and the coverage of every Apex class and trigger
     of the plan against minCoveragePerClass.

Exit 0 only when the validation succeeded, every mapped test passed and every class
reached the coverage floor.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_scope  # noqa: E402

TIMEOUT_MINUTES = 30


class ValidationError(Exception):
    pass


def as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def as_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def as_bool(value) -> bool:
    return value is True or str(value).lower() == "true"


def load_config(root: Path) -> dict:
    cfg = json.loads((root / "pipeline.config.json").read_text(encoding="utf-8"))
    aliases = [cfg["devOrgAlias"], *[a for a in cfg.get("extraOrgAliases", []) if a != cfg["devOrgAlias"]]]
    return {"alias": cfg["devOrgAlias"], "aliases": aliases, "floor": int(cfg.get("minCoveragePerClass", 85))}


def target_alias(task: dict, cfg: dict) -> str:
    """The task's target_org, or devOrgAlias when the task names none."""
    alias = task.get("target_org") or cfg["alias"]
    if alias not in cfg["aliases"]:
        raise ValidationError(f"target_org {alias!r} is not a pipeline org ({', '.join(cfg['aliases'])})")
    return alias


def load_guard():
    """The hook's own check, so this script obeys exactly the same rules."""
    path = ROOT / ".claude" / "hooks" / "guard_sf.py"
    spec = importlib.util.spec_from_file_location("guard_sf", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def guarded(argv: list[str], root: Path) -> None:
    guard = load_guard()
    previous = os.environ.get("CLAUDE_PROJECT_DIR")
    os.environ["CLAUDE_PROJECT_DIR"] = str(root)
    try:
        guard.check_shell(" ".join(_quote(a) for a in argv))
    except guard.Blocked as exc:
        raise ValidationError(f"guard blocked the command: {exc}") from None
    finally:
        if previous is None:
            os.environ.pop("CLAUDE_PROJECT_DIR", None)
        else:
            os.environ["CLAUDE_PROJECT_DIR"] = previous


def _quote(arg: str) -> str:
    return f'"{arg}"' if any(c in arg for c in " '") else arg


# --------------------------------------------------------------------- commands


def validate_command(plan: dict, alias: str) -> list[str]:
    cmd = ["sf", "project", "deploy", "validate"]
    for f in plan["files"]:
        cmd += ["--source-dir", f["path"]]
    tests = plan.get("test_classes") or []
    if tests:
        cmd += ["--test-level", "RunSpecifiedTests"]
        for t in tests:
            cmd += ["--tests", t]
    else:
        cmd += ["--test-level", "RunLocalTests"]
    cmd += ["--target-org", alias, "--wait", str(TIMEOUT_MINUTES), "--json"]
    return cmd


def report_command(job_id: str, alias: str) -> list[str]:
    return ["sf", "project", "deploy", "report", "--job-id", job_id, "--target-org", alias,
            "--wait", str(TIMEOUT_MINUTES), "--json"]


def run_sf(argv: list[str], root: Path) -> dict:
    guarded(argv, root)
    exe = shutil.which("sf")
    if not exe:
        raise ValidationError("the Salesforce CLI (sf) is not on PATH")
    proc = subprocess.run([exe, *argv[1:]], cwd=root, capture_output=True, text=True,
                          timeout=(TIMEOUT_MINUTES + 5) * 60, encoding="utf-8", errors="replace")
    return parse_json(proc.stdout, " ".join(argv[:4]))


def parse_json(text: str, what: str) -> dict:
    start = text.find("{")
    if start < 0:
        raise ValidationError(f"{what}: no JSON in the output")
    try:
        return json.loads(text[start:])
    except ValueError as exc:
        raise ValidationError(f"{what}: output is not valid JSON ({exc})") from None


# --------------------------------------------------------------------- reading the result


def deploy_status(envelope: dict) -> tuple[dict | None, str | None]:
    """(result with details, job id). result is None when sf reported only an error."""
    result = envelope.get("result")
    if isinstance(result, dict) and "details" in result:
        return result, result.get("id")
    data = envelope.get("data") or {}
    job = data.get("deployId") if isinstance(data, dict) else None
    if not job and isinstance(result, dict):
        job = result.get("id")
    return None, job


def summarize(result: dict, plan: dict, floor: int, envelope_message: str = "") -> dict:
    details = result.get("details") or {}
    rtr = details.get("runTestResult") or {}

    failures = [
        {"test": f"{f.get('name')}.{f.get('methodName')}", "message": (f.get("message") or "")[:500]}
        for f in as_list(rtr.get("failures"))
    ]
    passed = {f"{s.get('name')}.{s.get('methodName')}" for s in as_list(rtr.get("successes"))}
    failed = {f["test"] for f in failures}

    criteria = []
    for e in plan.get("verification", []):
        if e["verified_by"] != "apex-test":
            continue
        ref = e["reference"]
        state = "passed" if ref in passed else "failed" if ref in failed else "not-run"
        criteria.append({"criterion": e["criterion"], "test": ref, "result": state})

    covered = {}
    for c in as_list(rtr.get("codeCoverage")):
        total = as_int(c.get("numLocations"))
        missed = as_int(c.get("numLocationsNotCovered"))
        pct = 100.0 if total == 0 else round(100.0 * (total - missed) / total, 1)
        covered[c.get("name")] = pct
    coverage = []
    for f in plan["files"]:
        if f["agent"] != "dev-apex":
            continue
        name = Path(f["path"]).stem
        pct = covered.get(name)
        coverage.append({"name": name, "percent": pct if pct is not None else 0.0, "floor": floor,
                         "ok": pct is not None and pct >= floor})

    component_failures = [
        {"file": m.get("fileName") or m.get("fullName"), "line": as_int(m.get("lineNumber"), None),
         "problem": (m.get("problem") or "")[:500]}
        for m in as_list(details.get("componentFailures"))
        if str(m.get("problemType", "Error")) != "Warning"
    ]

    deploy_ok = as_bool(result.get("success")) and result.get("status") == "Succeeded"
    tests_ok = as_int(rtr.get("numFailures")) == 0 and not failures
    criteria_ok = all(c["result"] == "passed" for c in criteria)
    coverage_ok = all(c["ok"] for c in coverage)
    ok = deploy_ok and tests_ok and criteria_ok and coverage_ok and not component_failures

    problems = []
    if not deploy_ok:
        problems.append(f"validation status {result.get('status')!r}" + (f": {envelope_message}" if envelope_message else ""))
    problems += [f"component {c['file']}: {c['problem']}" for c in component_failures]
    problems += [f"test {f['test']} failed: {f['message']}" for f in failures]
    problems += [f"criterion {c['criterion']}: {c['test']} {c['result']}" for c in criteria if c["result"] != "passed"]
    problems += [f"coverage {c['name']}: {c['percent']}% < {floor}%" for c in coverage if not c["ok"]]

    return {
        "status": "passed" if ok else "failed",
        "job_id": result.get("id"),
        "check_only": as_bool(result.get("checkOnly")),
        "deploy_status": result.get("status"),
        "tests_run": as_int(rtr.get("numTestsRun")),
        "test_failures": failures,
        "criteria": criteria,
        "coverage": coverage,
        "component_failures": component_failures,
        "problems": problems,
    }


# --------------------------------------------------------------------- main


def validate(root: Path, task_id: str, from_json: Path | None = None, base: str = "origin/main") -> dict:
    problems = check_scope.check(root, task_id, base, reviewed=True)
    if problems:
        raise ValidationError("check_scope --reviewed failed:\n  " + "\n  ".join(problems))
    plan = json.loads((root / "tasks" / f"{task_id}.plan.json").read_text(encoding="utf-8"))
    cfg = load_config(root)
    task = json.loads((root / "tasks" / f"{task_id}.json").read_text(encoding="utf-8"))
    alias = target_alias(task, cfg)
    if not from_json:  # parsing a saved result touches no org; a real validation needs the gate (G8)
        import check_org

        try:
            check_org.require(root, alias)
        except check_org.GateError as exc:
            raise ValidationError(str(exc)) from None
    command = validate_command(plan, alias)
    guarded(command, root)

    if from_json:
        envelope = parse_json(from_json.read_text(encoding="utf-8"), from_json.name)
    else:
        envelope = run_sf(command, root)
    result, job = deploy_status(envelope)
    if result is None:
        if not job:
            raise ValidationError(f"validation failed before it started: {envelope.get('message', envelope)}")
        if from_json:
            raise ValidationError(f"the saved output has no details; run `sf project deploy report --job-id {job}`")
        report = run_sf(report_command(job, alias), root)
        result, _ = deploy_status(report)
        if result is None:
            raise ValidationError(f"no details for job {job}: {report.get('message', report)}")

    summary = summarize(result, plan, cfg["floor"], envelope.get("message", "") if envelope.get("status") else "")
    if not summary["check_only"]:
        raise ValidationError("the org reports a deploy that is not check-only; stop and tell the human")
    record = {
        "schema_version": 1,
        "task_id": task_id,
        "validated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "target_org": alias,
        "command": " ".join(_quote(a) for a in command),
        **summary,
    }
    out = root / "tasks" / f"{task_id}.validation.json"
    out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return record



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
    ap.add_argument("--from-json", type=Path, help="parse a saved `sf ... --json` output instead of calling sf")
    ap.add_argument("--base", default="origin/main")
    args = ap.parse_args(argv)
    try:
        record = validate(ROOT, args.task_id, args.from_json, args.base)
    except ValidationError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"{args.task_id}: validation {record['status']} (job {record['job_id']}, {record['tests_run']} tests run)")
    for c in record["criteria"]:
        print(f"  criterion {c['criterion']}: {c['test']} {c['result']}")
    for c in record["coverage"]:
        print(f"  coverage {c['name']}: {c['percent']}% (floor {c['floor']}%) {'ok' if c['ok'] else 'LOW'}")
    for p in record["problems"]:
        print(f"  - {p}")
    return 0 if record["status"] == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
