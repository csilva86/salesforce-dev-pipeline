#!/usr/bin/env python3
"""Close the loop (M5): prove that a gap the pipeline built is met in the org.

    python scripts/close_loop.py <TASK_ID> <path to Org Assessment results.json>

Run it after the PR was merged and deployed, and Org Assessment ran again on that org
with the same requirements. It checks that:

  - the task came from an Org Assessment gap and its run passed validation;
  - the results are from the same project and newer than the gaps the task came from;
  - the task's check is `met` in those results.

It writes tasks/<TASK_ID>.closed.json (no paths: the results file is identified by its
SHA-256, like the gaps file). Exit 0 when the gap is closed, 1 when it is still open,
2 when the results cannot decide (wrong project, older run, check missing or in error).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LoopError(Exception):
    pass


def _load(path: Path, what: str) -> tuple[dict, bytes]:
    try:
        raw = path.read_bytes()
        return json.loads(raw.decode("utf-8-sig")), raw
    except FileNotFoundError:
        raise LoopError(f"{what} not found: {path.name}") from None
    except (UnicodeDecodeError, ValueError) as exc:
        raise LoopError(f"{what} is not valid JSON: {exc}") from None


def _when(value) -> datetime:
    try:
        dt = datetime.fromisoformat(str(value))
    except ValueError:
        raise LoopError(f"not a date: {value!r}") from None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def close(root: Path, task_id: str, results_path: Path) -> dict:
    task, _ = _load(root / "tasks" / f"{task_id}.json", "task")
    if task.get("source") != "org-assessment":
        raise LoopError(f"{task_id} is a written requirement: there is no assessment check to close")
    origin = task["origin"]
    validation, _ = _load(root / "tasks" / f"{task_id}.validation.json", "validation")
    if validation.get("status") != "passed":
        raise LoopError(f"{task_id}: the run never passed validation; nothing to close")

    results, raw = _load(results_path, "results")
    if not isinstance(results.get("results"), list) or "generated_at" not in results:
        raise LoopError("results.json: expected Org Assessment results (generated_at and a results list)")

    status, summary = "inconclusive", ""
    reason = None
    if origin.get("project") and results.get("project") != origin["project"]:
        reason = f"results are for project {results.get('project')!r}, the gap came from {origin['project']!r}"
    elif _when(results["generated_at"]) <= _when(origin["generated_at"]):
        reason = "results are not newer than the gaps the task came from; run the assessment again"
    else:
        found = next((r for r in results["results"] if r.get("check_id") == origin["check_id"]), None)
        if found is None:
            reason = f"check {origin['check_id']} is not in the results (was the requirements file changed?)"
        elif found.get("status") == "met":
            status = "closed"
        elif found.get("status") in ("not_met", "partial"):
            status = "open"
        else:
            reason = f"check {origin['check_id']} is {found.get('status')!r}, not a verdict"
        if found is not None:
            summary = str(found.get("summary") or "")[:500]

    record = {
        "schema_version": 1,
        "task_id": task_id,
        "check_id": origin["check_id"],
        "project": results.get("project"),
        "assessed_at": str(results["generated_at"]),
        "results_sha256": hashlib.sha256(raw).hexdigest(),
        "status": status,
        "summary": summary,
        "reason": reason,
        "recorded_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
    }
    out = root / "tasks" / f"{task_id}.closed.json"
    out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    return record


def utf8_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv: list[str] | None = None) -> int:
    utf8_output()
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("task_id")
    ap.add_argument("results", type=Path)
    args = ap.parse_args(argv)
    try:
        record = close(ROOT, args.task_id, args.results)
    except LoopError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if record["status"] == "closed":
        print(f"{args.task_id}: closed. Check {record['check_id']} is met ({record['assessed_at']}). {record['summary']}")
        return 0
    if record["status"] == "open":
        print(f"{args.task_id}: still open. Check {record['check_id']}: {record['summary']}")
        return 1
    print(f"{args.task_id}: inconclusive. {record['reason']}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
