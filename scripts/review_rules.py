#!/usr/bin/env python3
"""Mechanical part of the review checklist for Apex (Gate 2).

    python scripts/review_rules.py                       # every class and trigger in force-app
    python scripts/review_rules.py <file.cls> ...        # these files
    python scripts/review_rules.py --task <TASK_ID>      # the Apex files of the task's plan,
                                                         # plus: every planned test method exists
    add --json for machine-readable output

Exit code 1 when there is at least one blocker. The reviewer subagent gets
this output and judges what a script cannot (business logic, negative cases,
whether the tests really prove the criteria).

Rules (blockers unless marked):
  APX-LOOP-SOQL      SOQL or Database.query inside a loop body
  APX-LOOP-DML       DML inside a loop body
  APX-USER-MODE      SOQL without WITH USER_MODE / DML without AccessLevel.USER_MODE (non-test code)
  APX-SHARING        class without `with sharing` or `inherited sharing` (non-test code;
                     `without sharing` is a warning the plan must justify)
  APX-HARDCODED-ID   a Salesforce record id in a string literal
  APX-SOQL-INJECTION dynamic SOQL built by concatenation without String.escapeSingleQuotes
  TRG-LOGIC          SOQL or DML in a trigger body (logic belongs in a handler class)
  TST-NO-ASSERT      a test method without an assert
  TST-SEEALLDATA     @IsTest(SeeAllData=true)
  TST-NO-BULK        (warning) a test class with no 200-record case
  MAP-TEST           (with --task) a test method the plan names does not exist

Exceptions: a task may list `exceptions` a person accepted (APX-USER-MODE or APX-SHARING, for one
named class or trigger, with a reason). With --task, matching findings are reported as `accepted`
instead of `blocker`; the reviewer still judges whether the reason holds.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "force-app" / "main" / "default"

# 3-char key prefix, 2-char pod, reserved '0', 9-char record number, optional 3-char checksum.
SF_ID = re.compile(r"^(?=[0-9A-Za-z]*\d)[0-9A-Za-z]{5}0[0-9A-Za-z]{9}(?:[0-9A-Za-z]{3})?$")
DML_STATEMENT = re.compile(r"(?:^|(?<=[;{})]))\s*(insert|update|upsert|delete|undelete|merge)\s+(?=[\w\[(])", re.I | re.M)
DML_METHOD = re.compile(r"\bDatabase\s*\.\s*(insert|update|upsert|delete|undelete|merge)\w*\s*\(", re.I)
SOQL_INLINE = re.compile(r"\[\s*SELECT\b", re.I)
SOQL_DYNAMIC = re.compile(r"\bDatabase\s*\.\s*(query|queryWithBinds|countQuery|getQueryLocator)\s*\(", re.I)
LOOP_HEAD = re.compile(r"\b(for|while)\s*\(", re.I)
DO_HEAD = re.compile(r"\bdo\s*\{", re.I)
CLASS_DECL = re.compile(
    r"\b((?:public|private|global|protected)\s+)?((?:with|without|inherited)\s+sharing\s+)?"
    r"((?:virtual|abstract)\s+)?class\s+(\w+)",
    re.I,
)
VOID_METHOD = re.compile(r"\bvoid\s+(\w+)\s*\(", re.I)
ASSERT = re.compile(r"\b(Assert\s*\.\s*\w+|System\s*\.\s*assert\w*)\s*\(", re.I)


EXCEPTABLE = {"APX-USER-MODE", "APX-SHARING"}


@dataclass
class Finding:
    rule: str
    severity: str  # "blocker" | "warning" | "accepted"
    file: str
    line: int
    message: str


# --------------------------------------------------------------------- source handling


class Source:
    """Apex text with comments blanked and string contents masked, offsets preserved."""

    def __init__(self, path: Path, text: str):
        self.path = path
        self.text = text
        self.code, self.strings = self._mask(text)
        self.lower = self.code.lower()

    @staticmethod
    def _mask(text: str) -> tuple[str, list[tuple[int, str]]]:
        out = list(text)
        strings: list[tuple[int, str]] = []
        i, n = 0, len(text)
        while i < n:
            c = text[i]
            if text.startswith("//", i):
                j = text.find("\n", i)
                j = n if j < 0 else j
                for k in range(i, j):
                    out[k] = " "
                i = j
            elif text.startswith("/*", i):
                j = text.find("*/", i + 2)
                j = n if j < 0 else j + 2
                for k in range(i, j):
                    if out[k] != "\n":
                        out[k] = " "
                i = j
            elif c == "'":
                j = i + 1
                buf = []
                while j < n and text[j] != "'":
                    if text[j] == "\\" and j + 1 < n:
                        buf.append(text[j : j + 2])
                        j += 2
                        continue
                    buf.append(text[j])
                    j += 1
                for k in range(i + 1, min(j, n)):
                    if out[k] != "\n":
                        out[k] = "x"
                strings.append((i, "".join(buf)))
                i = j + 1
            else:
                i += 1
        return "".join(out), strings

    def line(self, offset: int) -> int:
        return self.text.count("\n", 0, offset) + 1

    def match_brace(self, open_at: int, open_ch: str = "{", close_ch: str = "}") -> int:
        depth = 0
        for k in range(open_at, len(self.code)):
            ch = self.code[k]
            if ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return k
        return len(self.code) - 1

    def loop_bodies(self) -> list[tuple[int, int]]:
        bodies = []
        for m in LOOP_HEAD.finditer(self.code):
            close = self.match_brace(m.end() - 1, "(", ")")
            k = close + 1
            while k < len(self.code) and self.code[k].isspace():
                k += 1
            if k < len(self.code) and self.code[k] == "{":
                bodies.append((k, self.match_brace(k)))
            else:
                end = self.code.find(";", k)
                bodies.append((k, len(self.code) if end < 0 else end))
        for m in DO_HEAD.finditer(self.code):
            start = m.end() - 1
            bodies.append((start, self.match_brace(start)))
        return bodies

    def in_loop(self, offset: int, bodies) -> bool:
        return any(a <= offset <= b for a, b in bodies)

    def is_test_class(self) -> bool:
        m = CLASS_DECL.search(self.code)
        return bool(m) and "@istest" in self.lower[: m.start()]


# --------------------------------------------------------------------- rules


def _f(src: Source, rule: str, sev: str, offset: int, msg: str) -> Finding:
    try:
        rel = src.path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        rel = src.path.as_posix()
    return Finding(rule, sev, rel, src.line(offset), msg)


def soql_spans(src: Source) -> list[tuple[int, int]]:
    spans = []
    for m in SOQL_INLINE.finditer(src.code):
        spans.append((m.start(), src.match_brace(m.start(), "[", "]")))
    return spans


def dml_offsets(src: Source) -> list[tuple[int, str, bool]]:
    """(offset, verb, is_method_call)"""
    found = [(m.start(1), m.group(1).lower(), False) for m in DML_STATEMENT.finditer(src.code)]
    found += [(m.start(), m.group(1).lower(), True) for m in DML_METHOD.finditer(src.code)]
    return sorted(found)


def check_loops(src: Source) -> list[Finding]:
    bodies = src.loop_bodies()
    out = []
    for a, _ in soql_spans(src):
        if src.in_loop(a, bodies):
            out.append(_f(src, "APX-LOOP-SOQL", "blocker", a, "SOQL inside a loop: query once before the loop."))
    for m in SOQL_DYNAMIC.finditer(src.code):
        if src.in_loop(m.start(), bodies):
            out.append(_f(src, "APX-LOOP-SOQL", "blocker", m.start(), "Database query inside a loop."))
    for off, verb, _ in dml_offsets(src):
        if src.in_loop(off, bodies):
            out.append(_f(src, "APX-LOOP-DML", "blocker", off, f"{verb} inside a loop: collect records, DML once."))
    return out


def check_user_mode(src: Source) -> list[Finding]:
    out = []
    for a, b in soql_spans(src):
        if "with user_mode" not in src.lower[a:b]:
            out.append(_f(src, "APX-USER-MODE", "blocker", a, "SOQL without WITH USER_MODE."))
    for m in SOQL_DYNAMIC.finditer(src.code):
        close = src.match_brace(m.end() - 1, "(", ")")
        if "accesslevel.user_mode" not in src.lower[m.start():close]:
            out.append(_f(src, "APX-USER-MODE", "blocker", m.start(), "Dynamic query without AccessLevel.USER_MODE."))
    for off, verb, is_method in dml_offsets(src):
        if not is_method:
            out.append(_f(src, "APX-USER-MODE", "blocker", off,
                          f"`{verb}` statement runs in system mode: use Database.{verb}(records, AccessLevel.USER_MODE)."))
        else:
            close = src.match_brace(src.code.find("(", off), "(", ")")
            if "accesslevel.user_mode" not in src.lower[off:close]:
                out.append(_f(src, "APX-USER-MODE", "blocker", off, f"Database.{verb} without AccessLevel.USER_MODE."))
    return out


def check_sharing(src: Source) -> list[Finding]:
    m = CLASS_DECL.search(src.code)
    if not m:
        return []
    sharing = (m.group(2) or "").lower()
    if sharing.startswith("without"):
        return [_f(src, "APX-SHARING", "warning", m.start(), "`without sharing`: the plan must say why.")]
    if not sharing:
        return [_f(src, "APX-SHARING", "blocker", m.start(), "Declare `with sharing` (or `inherited sharing`).")]
    return []


def check_ids(src: Source) -> list[Finding]:
    return [
        _f(src, "APX-HARDCODED-ID", "blocker", off, f"Hardcoded record id '{val}': query it or use custom metadata.")
        for off, val in src.strings
        if SF_ID.match(val)
    ]


def check_injection(src: Source) -> list[Finding]:
    out = []
    for m in SOQL_DYNAMIC.finditer(src.code):
        close = src.match_brace(m.end() - 1, "(", ")")
        arg = src.code[m.end():close]
        if "+" in arg and "escapesinglequotes" not in arg.lower():
            out.append(_f(src, "APX-SOQL-INJECTION", "blocker", m.start(),
                          "Query string built by concatenation: use bind variables (Database.queryWithBinds)."))
    for m in re.finditer(r"\b(?:String\s+)?(\w+)\s*=\s*'xx*[^;]*\+[^;]*;", src.code):
        seg = src.text[m.start():m.end()].lower()
        if "select " in seg and "escapesinglequotes" not in seg:
            var = m.group(1)
            if re.search(rf"\bDatabase\s*\.\s*query\w*\s*\(\s*{re.escape(var)}\b", src.code):
                out.append(_f(src, "APX-SOQL-INJECTION", "blocker", m.start(),
                              f"`{var}` concatenates input into SOQL that Database.query runs."))
    return out


def test_methods(src: Source) -> list[tuple[str, int, int, int]]:
    """(name, header_offset, body_start, body_end) of test methods."""
    out = []
    for m in VOID_METHOD.finditer(src.code):
        before = src.code[: m.start()]
        cut = max(before.rfind("{"), before.rfind("}"), before.rfind(";"))
        prefix = src.lower[cut + 1 : m.start()]
        if "@istest" not in prefix and "testmethod" not in prefix:
            continue
        paren = src.match_brace(m.end() - 1, "(", ")")
        open_brace = src.code.find("{", paren)
        if open_brace < 0:
            continue
        out.append((m.group(1), m.start(), open_brace, src.match_brace(open_brace)))
    return out


def check_tests(src: Source) -> list[Finding]:
    out = []
    if re.search(r"seealldata\s*=\s*true", src.lower):
        off = src.lower.find("seealldata")
        out.append(_f(src, "TST-SEEALLDATA", "blocker", off, "SeeAllData=true: create test data in @TestSetup."))
    for name, head, a, b in test_methods(src):
        if not ASSERT.search(src.code[a:b]):
            out.append(_f(src, "TST-NO-ASSERT", "blocker", head, f"Test method {name} has no assert."))
    if not re.search(r"\b200\b", src.code):
        out.append(_f(src, "TST-NO-BULK", "warning", 0, "No 200-record (bulk) case in this test class."))
    return out


def check_trigger(src: Source) -> list[Finding]:
    out = []
    for a, _ in soql_spans(src):
        out.append(_f(src, "TRG-LOGIC", "blocker", a, "SOQL in a trigger: move logic to the handler class."))
    for off, verb, _ in dml_offsets(src):
        out.append(_f(src, "TRG-LOGIC", "blocker", off, f"{verb} in a trigger: move logic to the handler class."))
    return out


def review_file(path: Path) -> list[Finding]:
    src = Source(path, path.read_text(encoding="utf-8-sig"))
    findings: list[Finding] = []
    if path.suffix == ".trigger":
        findings += check_trigger(src) + check_loops(src) + check_ids(src)
    elif src.is_test_class():
        findings += check_tests(src) + check_loops(src) + check_ids(src)
    else:
        findings += (check_loops(src) + check_user_mode(src) + check_sharing(src)
                     + check_ids(src) + check_injection(src))
    # one finding per rule and line
    unique = {(f.rule, f.file, f.line): f for f in findings}
    return sorted(unique.values(), key=lambda f: (f.file, f.line, f.rule))


# --------------------------------------------------------------------- task mode


def task_files_and_mapping(root: Path, task_id: str) -> tuple[list[Path], list[Finding]]:
    plan_path = root / "tasks" / f"{task_id}.plan.json"
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    files = [root / f["path"] for f in plan["files"] if f["path"].endswith((".cls", ".trigger"))]
    findings = []
    plan_rel = f"tasks/{task_id}.plan.json"
    for e in plan.get("verification", []):
        if e["verified_by"] != "apex-test":
            continue
        cls, _, method = e["reference"].partition(".")
        path = root / "force-app" / "main" / "default" / "classes" / f"{cls}.cls"
        if not path.is_file():
            findings.append(Finding("MAP-TEST", "blocker", plan_rel, 1,
                                    f"criterion {e['criterion']}: test class {cls} does not exist"))
            continue
        names = {n for n, *_ in test_methods(Source(path, path.read_text(encoding="utf-8-sig")))}
        if method not in names:
            findings.append(Finding("MAP-TEST", "blocker", plan_rel, 1,
                                    f"criterion {e['criterion']}: test method {cls}.{method} does not exist"))
    return files, findings


def apply_exceptions(findings: list[Finding], exceptions: list[dict] | None) -> list[Finding]:
    accepted = {(e["rule"], e["scope"]) for e in exceptions or [] if e.get("rule") in EXCEPTABLE}
    for f in findings:
        if f.severity == "blocker" and (f.rule, Path(f.file).stem) in accepted:
            f.severity = "accepted"
            f.message += " (accepted exception in the task)"
    return findings


def run(paths: list[Path], extra: list[Finding] | None = None, exceptions: list[dict] | None = None) -> list[Finding]:
    findings = list(extra or [])
    for p in paths:
        if p.is_file():
            findings += review_file(p)
    return apply_exceptions(findings, exceptions)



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
    ap.add_argument("paths", nargs="*")
    ap.add_argument("--task", help="review the Apex files of tasks/<TASK_ID>.plan.json")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    extra: list[Finding] = []
    exceptions = None
    if args.task:
        try:
            paths, extra = task_files_and_mapping(ROOT, args.task)
            task_path = ROOT / "tasks" / f"{args.task}.json"
            if task_path.is_file():
                exceptions = json.loads(task_path.read_text(encoding="utf-8")).get("exceptions")
        except (OSError, ValueError, KeyError) as exc:
            print(f"error: cannot read the plan of {args.task}: {exc}", file=sys.stderr)
            return 2
    elif args.paths:
        paths = [Path(p) for p in args.paths]
    else:
        paths = sorted([*SRC.glob("classes/*.cls"), *SRC.glob("triggers/*.trigger")])

    findings = run(paths, extra, exceptions)
    blockers = [f for f in findings if f.severity == "blocker"]
    accepted = [f for f in findings if f.severity == "accepted"]
    if args.json:
        print(json.dumps({"files": len(paths), "blockers": len(blockers), "accepted": len(accepted),
                          "findings": [asdict(f) for f in findings]}, indent=2))
    else:
        for f in findings:
            print(f"{f.severity.upper():8} {f.rule:19} {f.file}:{f.line}  {f.message}")
        warnings = len(findings) - len(blockers) - len(accepted)
        print(f"\n{len(paths)} file(s), {len(blockers)} blocker(s), {warnings} warning(s)"
              + (f", {len(accepted)} accepted exception(s)." if accepted else "."))
    return 1 if blockers else 0


if __name__ == "__main__":
    sys.exit(main())
