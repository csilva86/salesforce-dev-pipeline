#!/usr/bin/env python3
"""The org gate: the pipeline never touches a production org (G8).

    python scripts/check_org.py [--alias <alias>]        # default: devOrgAlias

Reads the Organization record once (read-only, through the guard hook's own check) and
writes runs/org-gate/<alias>.json with what it found and the decision. `validate_run.py`
refuses to validate against an alias without an allowed gate from the last 7 days, so the
check cannot be skipped. Allowed: a sandbox, a Developer Edition, or a trial/scratch org.
Everything else is treated as production and refused.

Exit codes: 0 allowed, 1 refused, 2 the org could not be read.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

GATE_DIR = Path("runs") / "org-gate"
MAX_AGE = timedelta(days=7)


class GateError(Exception):
    pass


def decide(org: dict) -> tuple[bool, str]:
    kind = org.get("OrganizationType") or "unknown"
    if org.get("IsSandbox") is True:
        return True, "sandbox"
    if kind == "Developer Edition":
        return True, "Developer Edition"
    if org.get("TrialExpirationDate"):
        return True, "trial or scratch org"
    return False, (f"{kind}, not a sandbox: treated as production. The pipeline never validates or "
                   "deploys to production; use a sandbox of the client.")


def query_command(alias: str) -> list[str]:
    return ["sf", "data", "query", "--file", "queries/organization.soql", "--target-org", alias, "--json"]


def run_sf(argv: list[str], root: Path) -> dict:
    import validate_run

    validate_run.guarded(argv, root)
    exe = shutil.which("sf")
    if not exe:
        raise GateError("the Salesforce CLI (sf) is not on PATH")
    proc = subprocess.run([exe, *argv[1:]], cwd=root, capture_output=True, text=True, timeout=300,
                          encoding="utf-8", errors="replace")
    try:
        return json.loads(proc.stdout)
    except ValueError:
        raise GateError((proc.stderr or proc.stdout).strip()[-300:] or f"sf exited with {proc.returncode}")


def gate(root: Path, alias: str, run=run_sf, now=None) -> dict:
    import validate_run

    cfg = validate_run.load_config(root)
    if alias not in cfg["aliases"]:
        raise GateError(f"{alias!r} is not a pipeline org ({', '.join(cfg['aliases'])})")
    envelope = run(query_command(alias), root)
    try:
        org = envelope["result"]["records"][0]
    except (KeyError, IndexError, TypeError):
        raise GateError(f"could not read the Organization record: {envelope.get('message', envelope)}")
    allowed, reason = decide(org)
    now = now or datetime.now(timezone.utc)
    record = {"alias": alias, "checked_at": now.replace(microsecond=0).isoformat().replace("+00:00", "Z"),
              "allowed": allowed, "reason": reason,
              "org": {k: org.get(k) for k in ("Id", "Name", "OrganizationType", "IsSandbox",
                                               "TrialExpirationDate", "InstanceName")}}
    out = root / GATE_DIR / f"{alias}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return record


def require(root: Path, alias: str, now=None) -> None:
    """Raise GateError unless a recent allowed gate exists for this alias."""
    path = root / GATE_DIR / f"{alias}.json"
    if not path.exists():
        raise GateError(f"no org gate for {alias!r}. Run `python scripts/check_org.py --alias {alias}` first "
                        "(the pipeline never touches production).")
    record = json.loads(path.read_text(encoding="utf-8"))
    if not record.get("allowed"):
        raise GateError(f"the org gate refused {alias!r}: {record.get('reason')}")
    checked = datetime.fromisoformat(record["checked_at"].replace("Z", "+00:00"))
    if (now or datetime.now(timezone.utc)) - checked > MAX_AGE:
        raise GateError(f"the org gate for {alias!r} is older than 7 days; run check_org.py again.")


def main(argv: list[str] | None = None) -> int:
    import validate_run

    validate_run.utf8_output()
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--alias")
    args = parser.parse_args(argv)
    alias = args.alias or validate_run.load_config(ROOT)["alias"]
    try:
        record = gate(ROOT, alias)
    except (GateError, validate_run.ValidationError) as exc:
        print(f"[check_org] {exc}", file=sys.stderr)
        return 2
    org = record["org"]
    print(f"{org['Name']} ({org['Id']}): {org['OrganizationType']}, sandbox: {org['IsSandbox']}")
    if not record["allowed"]:
        print(f"REFUSED: {record['reason']}", file=sys.stderr)
        return 1
    print(f"Allowed ({record['reason']}). Gate written to {GATE_DIR.as_posix()}/{alias}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
