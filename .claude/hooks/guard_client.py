#!/usr/bin/env python3
"""
Client folders of salesforce-delivery (G9): what the pipeline must never read.

When the pipeline works for salesforce-delivery, it reads the client's `avaliacao/.../gaps.json`
and works in the client's own construction repository (`construcao/`). The same client folder
holds the original document (`entrada/`), the anonymisation map (`privado/`) and the report with
the real names restored (`entrega/`). This hook blocks every read, search, write and shell command
that reaches those three folders or the map, inside any folder that has an `autorizacao.md`
(the mark of a salesforce-delivery client folder), and any shell command that names them.

Exit codes: 0 allowed, 2 blocked (the message on stderr is shown to Claude). Fails closed.
"""
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

SEALED = ("entrada", "privado", "entrega")
FILE_TOOLS = {"Read", "Write", "Edit", "MultiEdit", "NotebookEdit", "NotebookRead", "Grep", "Glob", "LS"}
SEALED_WORD = re.compile(r"(?<![\w-])(entrada|privado|entrega|mapa\.json)(?![\w-])", re.IGNORECASE)
REASON = ("salesforce-delivery G9: entrada/, privado/ and entrega/ of a client folder hold the client's "
          "original document, the anonymisation map and the real names. The pipeline never reads them: "
          "work from the gaps.json in avaliacao/ and in the client's construction repository.")


def norm(text):
    return unicodedata.normalize("NFC", text).replace("\\", "/").casefold()


def is_client_sealed(path_str):
    """True when the path goes through entrada/, privado/ or entrega/ of a client folder."""
    p = Path(os.path.expanduser(path_str.replace("\\", "/")))
    parts = [norm(x) for x in p.parts]
    for i, part in enumerate(parts):
        if part in SEALED or part == "mapa.json":
            parent = Path(*p.parts[:i]) if i else Path(".")
            if (parent / "autorizacao.md").exists() or part == "mapa.json":
                return True
    return False


def check(event):
    tool = event.get("tool_name")
    data = event.get("tool_input") or {}
    if not isinstance(tool, str) or not isinstance(data, dict):
        return "malformed hook input."
    if tool in ("Bash", "PowerShell"):
        if SEALED_WORD.search(str(data.get("command") or "")):
            return REASON
        return None
    if tool in FILE_TOOLS:
        for key in ("file_path", "path", "notebook_path"):
            value = data.get(key)
            if value and is_client_sealed(str(value)):
                return REASON
        if SEALED_WORD.search(str(data.get("pattern") or data.get("glob") or "")):
            return REASON
    return None


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8-sig") or "{}")
        reason = check(event)
    except Exception as exc:  # fail closed
        reason = f"guard error ({type(exc).__name__})."
    if reason:
        print(f"BLOCKED by client-folder guardrail: {reason}", file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
