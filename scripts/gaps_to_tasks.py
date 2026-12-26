#!/usr/bin/env python3
"""Turn Org Assessment gaps (or a written requirement) into pipeline tasks.

    python scripts/gaps_to_tasks.py from-gaps <gaps.json> [--only CHECK_ID ...] [--dry-run] [--force]
    python scripts/gaps_to_tasks.py from-requirement <requirement.json> [--dry-run] [--force]
    python scripts/gaps_to_tasks.py confirm <TASK_ID>          # human only: the guard blocks agents
    python scripts/gaps_to_tasks.py reopen <TASK_ID>           # human only: change a ready task, then confirm
    python scripts/gaps_to_tasks.py validate [task.json ...]   # default: every tasks/*.json

Every task is validated against contracts/task.schema.json before it is
written. Existing task files are never overwritten unless --force is given.

Triage decides `kind` from the failed rule's type (most precise), then from
the gap's area, and otherwise marks the task for a person to look at. Agents
only start on tasks whose status is `ready`.

Client data (guardrail G7): a task keeps the gap's check id, rule,
acceptance criteria and a trimmed copy of the evidence. It does not keep the
path of the gaps file or of the snapshot (they name the client's org); the
SHA-256 of the gaps file links the task back to it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "contracts" / "task.schema.json"
TASKS_DIR = ROOT / "tasks"
SCHEMA_VERSION = 1

AREAS = {"objects-config", "permissions", "automations", "licenses-users", "limits"}
GAP_STATUSES = {"not_met", "partial"}
SEVERITIES = {"high", "medium", "low"}
MAX_EVIDENCE = 20
MAX_LIST = 25

# Fallback when the rule type is unknown: kind and whether a person must confirm.
AREA_KIND = {
    "objects-config": ("metadata", False),
    "permissions": ("metadata", False),
    "automations": ("code", True),
    "licenses-users": ("admin-action", False),
    "limits": ("admin-action", False),
}


class TaskError(Exception):
    """A problem the user must fix (bad input, invalid task, existing file)."""


# --------------------------------------------------------------------- helpers


def _list(items) -> str:
    items = [str(i) for i in items or []]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


CONTENT_FIELDS = ("title", "business_rule", "area", "severity", "kind", "acceptance", "exceptions")


def content_sha256(task: dict) -> str:
    """Fingerprint of what a person agreed to. A ready task whose content no longer matches
    was changed after confirmation; check_scope.py refuses to run it."""
    content = {k: task.get(k) for k in CONTENT_FIELDS}
    if task.get("target_org") is not None:
        # Part of what was agreed, but only when set, so tasks confirmed before the
        # field existed keep their fingerprint.
        content["target_org"] = task["target_org"]
    return _sha256(json.dumps(content, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def task_id(prefix: str, raw: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9._-]+", "-", raw).strip("-._")[:64]
    if not slug:
        raise TaskError(f"cannot build a task id from {raw!r}")
    return f"{prefix}-{slug}"


SF_ID = re.compile(r"^[0-9A-Za-z]{15}(?:[0-9A-Za-z]{3})?$")
REDACTED_ID = "<record-id>"


def _looks_like_id(key: str, value) -> bool:
    """Salesforce record ids identify the client's org (G7): mask them in evidence."""
    if not isinstance(value, str) or not SF_ID.match(value):
        return False
    has_digit = any(c.isdigit() for c in value)
    return has_digit and (key.endswith(("Id", "ID", "_id")) or key == "id" or value.startswith("0"))


def _trim(value, depth: int = 0, key: str = ""):
    """Copy evidence values, capping list sizes and nesting and masking record ids
    (G7: keep only what code needs)."""
    if _looks_like_id(key, value):
        return REDACTED_ID
    if depth > 4:
        return "…"
    if isinstance(value, dict):
        return {str(k): _trim(v, depth + 1, str(k)) for k, v in list(value.items())[:MAX_LIST]}
    if isinstance(value, list):
        out = [_trim(v, depth + 1, key) for v in value[:MAX_LIST]]
        if len(value) > MAX_LIST:
            out.append(f"… {len(value) - MAX_LIST} more")
        return out
    return value


def trim_evidence(evidence) -> list[dict]:
    out = []
    for ev in (evidence or [])[:MAX_EVIDENCE]:
        if not isinstance(ev, dict) or not ev.get("file"):
            continue
        item = {"file": str(ev["file"])}
        for key in ("where", "values"):
            if isinstance(ev.get(key), dict):
                item[key] = _trim(ev[key])
        out.append(item)
    return out


# --------------------------------------------------------------------- triage


def missing_objects_in_report(report: dict) -> dict[str, str]:
    """Objects that some objects_exist gap in the same report says are missing -> that check id."""
    out: dict[str, str] = {}
    for gap in report.get("gaps") or []:
        if isinstance(gap, dict) and (gap.get("rule") or {}).get("type") == "objects_exist":
            for obj in _missing_objects(gap):
                out.setdefault(obj, str(gap.get("check_id")))
    return out


def _looks_like_profile(name: str) -> bool:
    # Permission set API names cannot contain spaces; profile names ("Standard User") usually do.
    return " " in name


def blockers(gap: dict, missing: dict[str, str]) -> list[str]:
    """Reasons a metadata/code task cannot start on its own, found by looking at the whole report."""
    rule = gap.get("rule") or {}
    reasons = []
    obj = rule.get("object")
    if obj and obj in missing and missing[obj] != gap.get("check_id"):
        reasons.append(
            f"Depends on {missing[obj]}: object {obj} is missing in the org, so this change cannot be "
            "deployed until that gap is closed."
        )
    if rule.get("type") in ("object_access", "system_permissions_absent"):
        profiles = [p for p in rule.get("permission_sets", []) if _looks_like_profile(str(p))]
        if profiles:
            reasons.append(
                f"{_list(profiles)} looks like a profile, not a permission set. The pipeline does not edit "
                "profiles; a person decides which permission set gets the change."
            )
    return reasons


def triage(gap: dict) -> tuple[str, bool, str, str]:
    """Return (kind, needs_confirmation, basis, reason) for one gap."""
    rule = gap.get("rule") or {}
    rtype = rule.get("type")
    area = gap.get("area")

    if rtype == "objects_exist":
        missing = _missing_objects(gap)
        custom = [o for o in missing if o.endswith("__c")]
        standard = [o for o in missing if not o.endswith("__c")]
        if missing and not standard:
            return "metadata", False, "rule-type", f"Custom object(s) {_list(custom)} can be built as metadata."
        if missing and not custom:
            return (
                "admin-action",
                False,
                "rule-type",
                f"Standard object(s) {_list(standard)} come from a Salesforce feature or license, not from code.",
            )
        return (
            "metadata",
            True,
            "rule-type",
            "Mix of standard and custom objects (or none reported missing): a person splits the work.",
        )
    if rtype == "picklist_values":
        return "metadata", False, "rule-type", "Picklist values are field metadata."
    if rtype == "object_access":
        return "metadata", False, "rule-type", "Object access is granted through permission set metadata."
    if rtype == "system_permissions_absent":
        return "metadata", False, "rule-type", "System permissions are removed in permission set metadata."
    if rtype == "no_legacy_automation":
        return (
            "code",
            True,
            "rule-type",
            "Legacy automation must be rebuilt before it is switched off. New Flows are out of scope, so the "
            "pipeline proposes an Apex trigger handler; a person confirms that target first.",
        )
    if rtype == "licenses_available":
        return "admin-action", False, "rule-type", "Licenses are bought or freed by an administrator."
    if rtype == "limit_usage_below":
        return "admin-action", False, "rule-type", "Limit usage is reduced or raised by an administrator."

    if area in AREA_KIND:
        kind, confirm = AREA_KIND[area]
        return kind, True, "area", f"Rule type {rtype!r} is unknown; kind suggested from area {area!r}."
    return "out-of-scope", False, "default", f"Unknown rule type {rtype!r} and area {area!r}."


def _missing_objects(gap: dict) -> list[str]:
    for ev in gap.get("evidence") or []:
        missing = (ev.get("values") or {}).get("missing") if isinstance(ev, dict) else None
        if isinstance(missing, list):
            return [str(m) for m in missing]
    return [str(o) for o in (gap.get("rule") or {}).get("objects", [])]


# --------------------------------------------------------------------- acceptance


def acceptance(gap: dict) -> list[str]:
    rule = gap.get("rule") or {}
    rtype = rule.get("type")
    items: list[str] = []

    if rtype == "objects_exist":
        items += [f"Object {o} exists in the org." for o in _missing_objects(gap)]
    elif rtype == "picklist_values":
        target = f"{rule.get('object')}.{rule.get('field')}"
        values = _list(rule.get("values", []))
        compare = "labels" if rule.get("compare") == "label" else "values"
        if rule.get("match", "exact") == "includes":
            items.append(f"The active {compare} of {target} include {values}.")
        else:
            items.append(f"The active {compare} of {target} are exactly {values}; no other value is active.")
        if rule.get("ordered"):
            items.append(f"{values} appear in this order in {target}.")
    elif rtype == "object_access":
        access = _list(rule.get("access", []))
        for ps in rule.get("permission_sets", []):
            items.append(f"Permission set {ps} grants {access} on {rule.get('object')}.")
    elif rtype == "system_permissions_absent":
        perms = _list(rule.get("permissions", []))
        for ps in rule.get("permission_sets", []):
            items.append(f"Permission set {ps} does not grant {perms}.")
    elif rtype == "no_legacy_automation":
        obj = rule.get("object")
        items += [
            f"No active workflow rule or Process Builder process remains on {obj}.",
            f"What the legacy automation on {obj} did is rebuilt and covered by Apex tests, "
            "including a 200-record bulk case.",
        ]
    elif rtype == "licenses_available":
        items.append(
            f"At least {rule.get('min_available')} {_list(rule.get('licenses', []))} licenses are available."
        )
    elif rtype == "limit_usage_below":
        items.append(f"Usage of {rule.get('limit')} is below {rule.get('max_percent')}%.")

    if not items and gap.get("what"):
        items.append(str(gap["what"]).strip())
    items.append(f"Org Assessment check {gap['check_id']} reports met when the assessment is run again.")
    # keep order, drop duplicates
    return list(dict.fromkeys(i for i in items if i and len(i) >= 5))


# --------------------------------------------------------------------- building tasks


def _require(obj: dict, keys, where: str) -> None:
    missing = [k for k in keys if k not in obj]
    if missing:
        raise TaskError(f"{where}: missing {', '.join(missing)}")


def load_gaps(path: Path) -> tuple[dict, str]:
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise TaskError(f"cannot read {path}: {exc.strerror}") from None
    try:
        data = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise TaskError(f"{path.name} is not valid JSON: {exc}") from None
    if not isinstance(data, dict):
        raise TaskError(f"{path.name}: expected an object with a 'gaps' list")
    _require(data, ("gaps", "generated_at"), path.name)
    if not isinstance(data["gaps"], list):
        raise TaskError(f"{path.name}: 'gaps' must be a list")
    return data, _sha256(raw)


def task_from_gap(gap: dict, report: dict, digest: str, missing: dict[str, str] | None = None) -> dict:
    where = f"gap {gap.get('check_id', '?')}"
    _require(gap, ("check_id", "business_rule_id", "area", "severity", "status", "summary"), where)
    if gap["status"] not in GAP_STATUSES:
        raise TaskError(f"{where}: status {gap['status']!r} is not a gap")
    if gap["severity"] not in SEVERITIES:
        raise TaskError(f"{where}: severity {gap['severity']!r} is unknown")

    kind, confirm, basis, reason = triage(gap)
    if kind in ("code", "metadata"):
        found = blockers(gap, missing_objects_in_report(report) if missing is None else missing)
        if found:
            confirm = True
            reason = " ".join([reason, *found])
    if kind in ("admin-action", "out-of-scope"):
        status = "not-for-pipeline"
    else:
        status = "needs-confirmation" if confirm else "ready"

    title = str(gap.get("what") or gap["summary"]).strip()
    if len(title) > 140:
        title = title[:139].rstrip() + "…"

    task = {
        "schema_version": SCHEMA_VERSION,
        "id": task_id("GAP", gap["check_id"]),
        "source": "org-assessment",
        "origin": {
            "project": report.get("project"),
            "check_id": str(gap["check_id"]),
            "business_rule_id": str(gap["business_rule_id"]),
            "gaps_sha256": digest,
            "generated_at": str(report["generated_at"]),
            "gap_status": gap["status"],
        },
        "title": title,
        "business_rule": str(gap.get("business_rule") or gap.get("what") or gap["summary"]).strip(),
        "area": gap["area"] if gap["area"] in AREAS else "other",
        "severity": gap["severity"],
        "kind": kind,
        "status": status,
        "triage": {"basis": basis, "reason": reason},
        "acceptance": acceptance(gap),
        "rule": gap.get("rule") or {"type": "unknown"},
        "evidence": trim_evidence(gap.get("evidence")),
    }
    if gap.get("recommendation"):
        task["recommendation"] = str(gap["recommendation"])[:2000]
    if status == "ready":
        task["triage"]["content_sha256"] = content_sha256(task)
    return task


def task_from_requirement(req: dict, text_bytes: bytes) -> dict:
    """A written requirement, already turned into fields by the orchestrator. Always needs confirmation."""
    _require(req, ("id", "title", "business_rule", "acceptance", "area", "severity", "kind"), "requirement")
    kind = req["kind"]
    status = "not-for-pipeline" if kind in ("admin-action", "out-of-scope") else "needs-confirmation"
    task = {
        "schema_version": SCHEMA_VERSION,
        "id": task_id("REQ", str(req["id"]).removeprefix("REQ-")),
        "source": "requirement",
        "origin": {"text_sha256": _sha256(text_bytes), "created_at": _now()},
        "title": req["title"],
        "business_rule": req["business_rule"],
        "area": req["area"],
        "severity": req["severity"],
        "kind": kind,
        "status": status,
        "triage": {
            "basis": "requirement",
            "reason": req.get("reason") or "Written requirement: a person confirms the task before agents start.",
        },
        "acceptance": list(req["acceptance"]),
        "evidence": [],
    }
    if req.get("exceptions"):
        task["exceptions"] = list(req["exceptions"])
    if req.get("target_org"):
        task["target_org"] = str(req["target_org"])
    return task


# --------------------------------------------------------------------- validation and output


def validator() -> Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def validation_errors(task: dict, v: Draft202012Validator | None = None) -> list[str]:
    v = v or validator()
    return [
        f"{'/'.join(map(str, e.absolute_path)) or '(task)'}: {e.message}"
        for e in sorted(v.iter_errors(task), key=lambda e: list(map(str, e.absolute_path)))
    ]


def dumps(task: dict) -> str:
    return json.dumps(task, indent=2, ensure_ascii=False) + "\n"


def write_tasks(tasks: list[dict], out: Path, force: bool, dry_run: bool) -> list[Path]:
    v = validator()
    problems = {t["id"]: validation_errors(t, v) for t in tasks}
    bad = {k: errs for k, errs in problems.items() if errs}
    if bad:
        lines = [f"{tid}: {err}" for tid, errs in bad.items() for err in errs]
        raise TaskError("invalid task(s), nothing written:\n  " + "\n  ".join(lines))

    ids = [t["id"] for t in tasks]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise TaskError(f"duplicate task ids: {', '.join(dupes)}")

    paths = [out / f"{t['id']}.json" for t in tasks]
    existing = [p.name for p in paths if p.exists()]
    if existing and not force:
        raise TaskError(
            "task file(s) already exist, nothing written (use --force to replace): " + ", ".join(existing)
        )
    if not dry_run:
        out.mkdir(parents=True, exist_ok=True)
        for task, path in zip(tasks, paths):
            path.write_text(dumps(task), encoding="utf-8", newline="\n")
    return paths


def summary_table(tasks: list[dict]) -> str:
    rows = [("TASK", "KIND", "STATUS", "SEVERITY", "TITLE")]
    rows += [(t["id"], t["kind"], t["status"], t["severity"], t["title"][:60]) for t in tasks]
    widths = [max(len(r[i]) for r in rows) for i in range(4)]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(r[:4], widths)) + "  " + r[4] for r in rows)


# --------------------------------------------------------------------- commands


def cmd_from_gaps(args) -> int:
    report, digest = load_gaps(Path(args.gaps))
    gaps = report["gaps"]
    if args.only:
        wanted = set(args.only)
        gaps = [g for g in gaps if g.get("check_id") in wanted]
        unknown = wanted - {g.get("check_id") for g in gaps}
        if unknown:
            raise TaskError(f"check id(s) not in the gaps file: {', '.join(sorted(unknown))}")
    missing = missing_objects_in_report(report)
    tasks = [task_from_gap(g, report, digest, missing) for g in gaps]
    paths = write_tasks(tasks, Path(args.out), args.force, args.dry_run)

    if report.get("not_assessed"):
        print(
            "warning: not assessed (collect again before trusting the gap list): "
            + ", ".join(map(str, report["not_assessed"])),
            file=sys.stderr,
        )
    if not tasks:
        print("No gaps: nothing to do.")
        return 0
    print(summary_table(tasks))
    counts = {s: sum(t["status"] == s for t in tasks) for s in ("ready", "needs-confirmation", "not-for-pipeline")}
    verb = "would write" if args.dry_run else "wrote"
    print(
        f"\n{verb} {len(paths)} task(s): {counts['ready']} ready, "
        f"{counts['needs-confirmation']} need confirmation, {counts['not-for-pipeline']} not for the pipeline."
    )
    return 0


def cmd_from_requirement(args) -> int:
    path = Path(args.requirement)
    try:
        raw = path.read_bytes()
        req = json.loads(raw.decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise TaskError(f"cannot read requirement {path}: {exc}") from None
    if not isinstance(req, dict):
        raise TaskError("requirement must be a JSON object")
    text = str(req.get("text") or "").encode("utf-8")
    if not text.strip():
        raise TaskError("requirement: 'text' (the original wording) is required")
    task = task_from_requirement(req, text)
    write_tasks([task], Path(args.out), args.force, args.dry_run)
    print(summary_table([task]))
    print(f"\n{task['id']} needs your confirmation: python scripts/gaps_to_tasks.py confirm {task['id']}")
    return 0


def cmd_confirm(args) -> int:
    path = Path(args.out) / f"{args.task_id}.json"
    try:
        task = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TaskError(f"cannot read {path}: {exc}") from None
    if task.get("status") != "needs-confirmation":
        raise TaskError(f"{args.task_id} is {task.get('status')!r}; only 'needs-confirmation' tasks are confirmed")
    task["status"] = "ready"
    task["triage"]["confirmed_at"] = _now()
    task["triage"]["content_sha256"] = content_sha256(task)
    errors = validation_errors(task)
    if errors:
        raise TaskError("task is invalid after confirmation:\n  " + "\n  ".join(errors))
    path.write_text(dumps(task), encoding="utf-8", newline="\n")
    print(f"{args.task_id} confirmed: ready for the agents.")
    return 0


def cmd_reopen(args) -> int:
    path = Path(args.out) / f"{args.task_id}.json"
    try:
        task = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise TaskError(f"cannot read {path}: {exc}") from None
    if task.get("status") != "ready":
        raise TaskError(f"{args.task_id} is {task.get('status')!r}; only 'ready' tasks are reopened")
    task["status"] = "needs-confirmation"
    task["triage"].pop("confirmed_at", None)
    task["triage"].pop("content_sha256", None)
    errors = validation_errors(task)
    if errors:
        raise TaskError("task is invalid after reopening:\n  " + "\n  ".join(errors))
    path.write_text(dumps(task), encoding="utf-8", newline="\n")
    print(f"{args.task_id} reopened: edit it, run `validate`, then `confirm` it again.")
    return 0


def cmd_validate(args) -> int:
    files = [Path(f) for f in args.files] or sorted(
        p for p in Path(args.out).glob("*.json") if not p.name.endswith((".plan.json", ".review.json", ".validation.json", ".closed.json"))
    )
    v = validator()
    failed = 0
    for f in files:
        try:
            task = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            print(f"FAIL {f.name}: {exc}")
            failed += 1
            continue
        errors = validation_errors(task, v) if isinstance(task, dict) else ["(task): not an object"]
        if isinstance(task, dict) and task.get("id") and f.stem != task["id"]:
            errors.append(f"(task): file name {f.name} does not match id {task['id']}")
        if errors:
            failed += 1
            print(f"FAIL {f.name}")
            for e in errors:
                print(f"     {e}")
        else:
            print(f"ok   {f.name}")
    print(f"\n{len(files) - failed} valid, {failed} invalid.")
    return 1 if failed else 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="gaps_to_tasks", description=__doc__.split("\n\n")[0])
    p.add_argument("--out", default=str(TASKS_DIR), help="tasks folder (default: tasks/)")
    sub = p.add_subparsers(dest="command", required=True)

    g = sub.add_parser("from-gaps", help="one task per gap in an Org Assessment gaps.json")
    g.add_argument("gaps")
    g.add_argument("--only", nargs="+", metavar="CHECK_ID", help="only these check ids")
    g.add_argument("--dry-run", action="store_true", help="validate and print, write nothing")
    g.add_argument("--force", action="store_true", help="replace existing task files")
    g.set_defaults(func=cmd_from_gaps)

    r = sub.add_parser("from-requirement", help="a task from a written requirement (needs confirmation)")
    r.add_argument("requirement")
    r.add_argument("--dry-run", action="store_true")
    r.add_argument("--force", action="store_true")
    r.set_defaults(func=cmd_from_requirement)

    c = sub.add_parser("confirm", help="mark a task ready (run by a person, not by an agent)")
    c.add_argument("task_id")
    c.set_defaults(func=cmd_confirm)

    o = sub.add_parser("reopen", help="make a ready task editable again (run by a person, not by an agent)")
    o.add_argument("task_id")
    o.set_defaults(func=cmd_reopen)

    v = sub.add_parser("validate", help="check task files against the schema")
    v.add_argument("files", nargs="*")
    v.set_defaults(func=cmd_validate)
    return p



def utf8_output() -> None:
    """Windows pipes default to the ANSI code page; print UTF-8 so names like 'Área' or '→' never crash."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

def main(argv: list[str] | None = None) -> int:
    utf8_output()
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except TaskError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
