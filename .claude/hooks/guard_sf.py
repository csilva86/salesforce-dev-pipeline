#!/usr/bin/env python3
"""PreToolUse guardrail for the Salesforce dev pipeline.

Claude Code runs this hook before every Bash, PowerShell, file and MCP tool
call. Exit code 0 lets the call through; exit code 2 blocks it and the text
on stderr is shown to the agent as the reason.

The hook fails closed: anything it cannot parse or does not recognise is
blocked. It enforces the pipeline guardrails:

  G1  Only the pipeline orgs. Every `sf` command that touches an org must name
      `--target-org`/`-o` equal to `devOrgAlias` or one of `extraOrgAliases`
      in pipeline.config.json.
  G2  No real deploy. Only `sf project deploy validate` (check-only, with
      tests) is allowed; `deploy start/quick/resume` are blocked.
  G5  A person approves. Agents cannot run `gaps_to_tasks.py confirm`; git
      writes only on pipeline/* branches (no push to main, no force push,
      no history rewrites); `gh` may open and read pull requests, never
      merge or change settings.
  G3  No data changes. `sf data` writes, anonymous Apex and
      `sf project delete` are blocked.
  G4  Write only in the lane. File tools may write force-app/, tasks/ and
      runs/ only; everything else (.claude/, .github/, scripts/, contracts/,
      tests/, config) is changed by the human through a PR. Reading CLI auth
      files, keys and .env files is blocked too.
"""

from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

CONFIG_FILE = "pipeline.config.json"

# --- sf command policy ------------------------------------------------------

# Allowed commands that talk to an org: they must target the dev org alias.
ORG_COMMANDS = {
    ("org", "list", "limits"),
    ("org", "list", "metadata-types"),
    ("org", "list", "metadata"),
    ("org", "list", "users"),
    ("data", "query"),
    ("sobject", "describe"),
    ("sobject", "list"),
    ("project", "retrieve", "start"),
    ("project", "deploy", "validate"),
    ("project", "deploy", "report"),
    ("apex", "run", "test"),
    ("apex", "get", "test"),
    ("limits", "api", "display"),
}

# Allowed commands that never need an org (or only list local aliases).
LOCAL_COMMANDS = {
    ("org", "list"),
    ("apex", "generate", "class"),
    ("apex", "generate", "trigger"),
    ("lightning", "generate", "component"),
    ("project", "generate", "manifest"),
    ("code-analyzer", "run"),
    ("code-analyzer", "rules"),
    ("code-analyzer", "config"),
    ("version",),
    ("help",),
}

# Blocked on purpose, with a reason the agent can act on. Checked before the
# allowlist so the message is specific; anything else is blocked as unknown.
BLOCKED_COMMANDS = [
    (("project", "deploy", "start"), "G2: real deploys are the human's job. Use `sf project deploy validate`."),
    (("project", "deploy", "quick"), "G2: quick deploy turns a validation into a real deploy."),
    (("project", "deploy", "resume"), "G2: resuming a deploy is a real deploy."),
    (("project", "delete"), "G3: deleting metadata from an org is not allowed."),
    (("data",), "G3: data changes are not allowed. Only `sf data query` is."),
    (("apex", "run"), "G3: anonymous Apex can change data. Only `sf apex run test` is allowed."),
    (("org", "display"), "Prints access tokens."),
    (("org", "list", "auth"), "Prints auth details."),
    (("org", "login"), "Authorising orgs is the human's job (see docs/setup.md)."),
    (("org", "logout"), "Changing org auth is the human's job."),
    (("org", "create"), "Creating orgs is out of scope."),
    (("org", "delete"), "Deleting orgs is out of scope."),
    (("org", "open"), "Opens a browser session with a frontdoor token."),
    (("alias",), "G1: aliases decide which org is targeted; only the human changes them."),
    (("config",), "G1: CLI config can change the default org; only the human changes it."),
    (("auth",), "Changing org auth is the human's job."),
    (("plugins",), "Installing CLI plugins changes the toolchain; ask the human."),
    (("api",), "Raw API calls bypass the command allowlist."),
    (("package",), "Packaging is out of scope."),
]

TEST_LEVELS_OK = {"RunSpecifiedTests", "RunLocalTests", "RunAllTestsInOrg", "RunRelevantTests"}

SF_PROGRAMS = {"sf", "sf.cmd", "sf.exe", "sfdx", "sfdx.cmd", "sfdx.exe"}

# Any mention of the CLI as a word. Used to catch invocations hidden inside
# `bash -c "..."`, `$(...)`, scripts piped to a shell, and so on.
SF_MENTION = re.compile(r"(?<![\w./\\-])sf(?:dx)?(?:\.cmd|\.exe)?(?=\s|$|[;&|)'\"`])")

def split_segments(command: str) -> list[str]:
    """Split on &&, ||, ;, | and newlines that are outside quotes. Unbalanced quotes
    leave the rest as one segment, which shlex then refuses (fail closed)."""
    segments, buf, quote, i = [], [], None, 0
    while i < len(command):
        c = command[i]
        if quote:
            if c == "\\" and quote == '"' and i + 1 < len(command):
                buf.append(command[i : i + 2])
                i += 2
                continue
            if c == quote:
                quote = None
            buf.append(c)
        elif c in "'\"":
            quote = c
            buf.append(c)
        elif command.startswith(("&&", "||"), i):
            segments.append("".join(buf))
            buf = []
            i += 2
            continue
        elif c in ";|\n":
            segments.append("".join(buf))
            buf = []
        else:
            buf.append(c)
        i += 1
    segments.append("".join(buf))
    return segments
ENV_ASSIGN = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")

# --- other shell policy -----------------------------------------------------

SALESFORCE_HOST = re.compile(r"(salesforce\.com|force\.com|salesforce-setup\.com|cloudforce\.com)", re.I)
HTTP_CLIENT = re.compile(r"(?<![\w-])(curl|wget|Invoke-RestMethod|Invoke-WebRequest|irm|iwr|http|httpie)(?![\w-])", re.I)
HTTP_WRITE = re.compile(
    r"(-X\s*(POST|PUT|PATCH|DELETE)|--request\s+(POST|PUT|PATCH|DELETE)|-Method\s+(Post|Put|Patch|Delete)"
    r"|(?<![\w-])(-d|--data\S*|-F|--form|-Body|-InFile)(?![\w-]))",
    re.I,
)

# G5: only a person confirms a task (marks it ready for the agents).
HUMAN_ONLY = re.compile(r"gaps_to_tasks(?:\.py)?\b[^\n;&|]*\b(?:confirm|reopen)\b")
# G9: only a person creates a client's construction repository (it names the client's org).
CLIENT_REPO = re.compile(r"(?<![\w-])client_repo(?:\.py)?(?![\w-])")

SECRET_PATH = re.compile(
    r"(?:^|[\s/\\\"'=])(?:\.sfdx?|\.sf)(?:[/\\]|$|\s)"  # CLI auth folders
    r"|(?:^|[\s/\\\"'=])\.env(?:\.[\w.-]+)?(?:$|\s|[\"'])"  # .env files
    r"|\.(?:key|pem|p12|pfx)(?:$|\s|[\"'])"  # key material
    r"|(?:^|[\s/\\\"'=])(?:id_rsa|id_ed25519)(?:$|\s)",
    re.I,
)

# --- MCP policy -------------------------------------------------------------

MCP_SALESFORCE = re.compile(r"salesforce|(?:^|_)sf(?:_|$)|sfdx", re.I)
MCP_WRITE_WORDS = re.compile(
    r"(create|update|delete|upsert|insert|deploy|execute|anonymous|run_apex|assign|activate|import|write|dml)",
    re.I,
)

# --- file policy ------------------------------------------------------------

WRITABLE_DIRS = ("force-app", "tasks", "runs")
PROTECTED_DIRS = (".claude", ".github", ".git", ".sf", ".sfdx")
PROTECTED_FILES = (CONFIG_FILE,)
WRITE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
READ_TOOLS = {"Read", "Grep", "Glob", "NotebookRead"}


class Blocked(Exception):
    pass


def block(reason: str) -> None:
    raise Blocked(reason)


# --- helpers ----------------------------------------------------------------


def project_dir() -> Path:
    return Path(os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()).resolve()


def dev_org_alias() -> str:
    path = project_dir() / CONFIG_FILE
    try:
        alias = json.loads(path.read_text(encoding="utf-8"))["devOrgAlias"]
    except (OSError, ValueError, KeyError, TypeError):
        block(f"G1: cannot read devOrgAlias from {CONFIG_FILE}; org commands stay blocked until it exists.")
    if not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", alias):
        block(f"G1: devOrgAlias in {CONFIG_FILE} is not a plain alias.")
    return alias


def allowed_org_aliases() -> list[str]:
    """devOrgAlias first, then extraOrgAliases: the only orgs a command may target.
    Extra orgs get exactly the same command allowlist (reads and check-only validation)."""
    aliases = [dev_org_alias()]
    try:
        extra = json.loads((project_dir() / CONFIG_FILE).read_text(encoding="utf-8")).get("extraOrgAliases", [])
    except (OSError, ValueError, AttributeError):
        block(f"G1: cannot read extraOrgAliases from {CONFIG_FILE}.")
    if not isinstance(extra, list) or not all(
        isinstance(a, str) and re.fullmatch(r"[A-Za-z0-9_.-]+", a) for a in extra
    ):
        block(f"G1: extraOrgAliases in {CONFIG_FILE} must be a list of plain aliases.")
    return aliases + [a for a in extra if a not in aliases]


def strip_redirections(words: list[str]) -> list[str]:
    out, skip = [], False
    for w in words:
        if skip:
            skip = False
            continue
        if re.fullmatch(r"\d*>>?|\d*<|&>|\d>&\d", w):
            skip = not re.fullmatch(r"\d>&\d", w)
            continue
        if re.match(r"^\d*>>?\S|^&>\S", w):
            continue
        out.append(w)
    return out


def split_words(segment: str) -> list[str]:
    try:
        return strip_redirections(shlex.split(segment, posix=True))
    except ValueError:
        block("Could not parse the command (unbalanced quotes).")
    return []  # unreachable


def flag_values(args: list[str], *names: str) -> list[str]:
    """Return every value given for the named flags (`--f v`, `--f=v`, `-o v`)."""
    values = []
    for i, a in enumerate(args):
        for n in names:
            if a == n:
                values.append(args[i + 1] if i + 1 < len(args) else "")
            elif n.startswith("--") and a.startswith(n + "="):
                values.append(a.split("=", 1)[1])
            elif not n.startswith("--") and a.startswith(n) and len(a) > len(n):
                values.append(a[len(n):].lstrip("="))
    return values


def command_path(args: list[str]) -> tuple[str, ...]:
    path = []
    for a in args:
        if a.startswith("-"):
            break
        path.append(a.lower())
    # `sf force:...` / `sf org:list` colon style
    if len(path) == 1 and ":" in path[0]:
        path = path[0].split(":")
    return tuple(path)


def starts_with(path: tuple[str, ...], prefix: tuple[str, ...]) -> bool:
    return path[: len(prefix)] == prefix


# --- sf -----------------------------------------------------------------------


def check_sf(program: str, args: list[str]) -> None:
    if program.lower().startswith("sfdx"):
        block("The legacy `sfdx` executable is not allowed; use `sf`.")

    if any(a in ("--help", "-h") for a in args) or args in ([], ["--version"], ["-v"]):
        return

    path = command_path(args)
    if path and path[0].startswith("force"):
        block("Legacy `force:` commands are not allowed; use the `sf` equivalents.")

    if any(a.startswith("--target-dev-hub") for a in args):
        block("G1: dev hub targeting is out of scope.")

    allowed_local = path in LOCAL_COMMANDS
    allowed_org = path in ORG_COMMANDS

    if not (allowed_local or allowed_org):
        for prefix, reason in BLOCKED_COMMANDS:
            if starts_with(path, prefix) and not (prefix == ("data",) and path == ("data", "query")):
                block(f"`sf {' '.join(path)}` is blocked. {reason}")
        block(f"`sf {' '.join(path) or '(no command)'}` is not on the pipeline allowlist.")

    targets = flag_values(args, "--target-org", "-o")
    alias = None
    if allowed_org or targets:
        aliases = allowed_org_aliases()
        alias = aliases[0]
        if not targets:
            block(f"G1: name the org explicitly with `--target-org {alias}` (default orgs are not trusted).")
        if any(t not in aliases for t in targets):
            allowed = ", ".join(f"`{a}`" for a in aliases)
            block(f"G1: only the pipeline orgs {allowed} may be targeted (got: {', '.join(targets)}).")

    if path == ("project", "deploy", "validate"):
        levels = flag_values(args, "--test-level", "-l")
        if not levels:
            block("G2: validation must run tests: add `--test-level RunSpecifiedTests --tests <Class>`.")
        if any(level not in TEST_LEVELS_OK for level in levels):
            block("G2: validation must run tests; NoTestRun is not allowed.")

    if path == ("project", "retrieve", "start") and flag_values(args, "--output-dir", "-r"):
        # retrieving outside the repo layout could overwrite protected files
        for d in flag_values(args, "--output-dir", "-r"):
            check_write_path(d, tool="sf project retrieve start --output-dir")


def find_sf_invocation(words: list[str]) -> tuple[str, list[str]] | None:
    i = 0
    while i < len(words) and ENV_ASSIGN.match(words[i]):
        name = words[i].split("=", 1)[0].upper()
        if name.startswith(("SF_", "SFDX_")):
            block(f"Setting {name} on the command line can change the target org or auth; not allowed.")
        i += 1
    rest = words[i:]
    if rest and rest[0] == "npx":
        rest = rest[1:]
        while rest and rest[0].startswith("-"):
            rest = rest[1:]
    if rest and rest[0] in ("&", "call", "cmd", "cmd.exe"):
        rest = rest[1:]
    if rest:
        prog = PureWindowsPath(PurePosixPath(rest[0]).name).name.lower()
        if prog in SF_PROGRAMS:
            return prog, rest[1:]
    return None


def check_shell(command: str) -> None:
    if not isinstance(command, str):
        block("Shell command is missing.")

    if SECRET_PATH.search(command):
        block("G4: CLI auth files, keys and .env files are off limits.")

    if CLIENT_REPO.search(command):
        block("G9: only a person creates a client's construction repository. Ask the human to run "
              "`python scripts/client_repo.py init <folder> --alias <client org alias>` in their own terminal.")
    if HUMAN_ONLY.search(command):
        block("G5: only a person confirms or reopens a task. Ask the human to run "
              "`python scripts/gaps_to_tasks.py confirm <id>` (or `reopen <id>`) in their own terminal.")

    if HTTP_CLIENT.search(command) and SALESFORCE_HOST.search(command) and HTTP_WRITE.search(command):
        block("G3: raw HTTP writes to Salesforce are not allowed.")

    mentions = len(SF_MENTION.findall(command))
    found = 0
    for segment in split_segments(command):
        segment = segment.strip()
        if not segment:
            continue
        words = split_words(segment)
        inv = find_sf_invocation(words)
        if inv:
            found += 1
            check_sf(*inv)
        else:
            check_tools(words)

    if mentions > found:
        block(
            "Found `sf` in a place the guard cannot check (subshell, script, variable). "
            "Run each `sf` command directly."
        )


# --- git and gh -----------------------------------------------------------------

PIPELINE_BRANCH = re.compile(r"^pipeline/[A-Za-z0-9][A-Za-z0-9._-]{0,70}$")
GIT_READ = {"status", "diff", "log", "show", "branch", "rev-parse", "ls-files", "fetch", "remote",
            "add", "restore", "switch", "checkout", "stash", "blame", "grep", "describe", "merge-base",
            "reflog", "shortlog", "cat-file", "ls-remote", "show-ref", "for-each-ref"}
GH_ALLOWED = {("pr", "create"), ("pr", "view"), ("pr", "checks"), ("pr", "status"), ("pr", "list"),
              ("pr", "diff"), ("auth", "status"), ("run", "list"), ("run", "view"), ("run", "watch")}


def current_branch() -> str:
    import subprocess

    try:
        out = subprocess.run(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=project_dir(),
                             capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def git_subcommand(args: list[str]) -> tuple[str, list[str]]:
    i = 0
    while i < len(args):
        a = args[i]
        if a == "-c":
            value = args[i + 1].lower() if i + 1 < len(args) else ""
            if value.startswith(("core.hookspath", "core.sshcommand", "core.worktree", "alias.")):
                block("G5: git options that redirect hooks, ssh or the work tree are not allowed.")
            i += 2
            continue
        if a == "-C" or a.startswith(("--git-dir", "--work-tree")):
            block("G5: run git in the repository itself (no -C, --git-dir or --work-tree).")
        if a.startswith("-"):
            i += 1
            continue
        return a.lower(), args[i + 1:]
    return "", []


def check_git(args: list[str]) -> None:
    sub, rest = git_subcommand(args)
    if not sub or sub in GIT_READ:
        if sub == "branch" and "main" in rest and any(
            a in ("-D", "-d", "--delete", "-m", "-M", "--move", "-f", "--force") for a in rest
        ):
            block("G5: main is protected.")
        return
    if sub == "commit":
        branch = current_branch()
        if not PIPELINE_BRANCH.match(branch):
            block(f"G5: commits only on a pipeline/* branch (current: {branch or 'unknown'}).")
        return
    if sub == "push":
        flags = [a for a in rest if a.startswith("-")]
        if any(f in ("-f", "-d", "--delete", "--mirror", "--all", "--tags", "--prune") or f.startswith("--force")
               for f in flags):
            block("G5: force pushes, deletes and bulk pushes are not allowed.")
        pos = [a for a in rest if not a.startswith("-")]
        if len(pos) != 2 or pos[0] != "origin":
            block("G5: push exactly one branch: `git push -u origin pipeline/<TASK_ID>`.")
        src, _, dst = pos[1].partition(":")
        if not PIPELINE_BRANCH.match(src) or (dst and dst != src):
            block("G5: the pipeline pushes only pipeline/* branches; main is merged by a person.")
        return
    block(f"G5: `git {sub}` changes history or settings; a person does it.")


def check_gh(args: list[str]) -> None:
    pos = [a for a in args if not a.startswith("-")]
    key = tuple(a.lower() for a in pos[:2])
    if key not in GH_ALLOWED:
        block(f"G5: `gh {' '.join(key) or ''}` is not allowed; the pipeline only opens and reads pull requests. "
              "Merging is the human's.")
    if key == ("pr", "create"):
        heads = flag_values(args, "--head", "-H")
        bases = flag_values(args, "--base", "-B")
        if not heads or not all(PIPELINE_BRANCH.match(h) for h in heads):
            block("G5: open pull requests from a pipeline/* branch with `--head pipeline/<TASK_ID>`.")
        if bases != ["main"]:
            block("G5: pull requests target main: `--base main`.")


def check_tools(words: list[str]) -> None:
    i = 0
    while i < len(words) and ENV_ASSIGN.match(words[i]):
        name = words[i].split("=", 1)[0].upper()
        if name.startswith("GIT_") and name not in ("GIT_TERMINAL_PROMPT",):
            block(f"G5: setting {name} can redirect git; not allowed.")
        i += 1
    rest = words[i:]
    if not rest:
        return
    prog = PureWindowsPath(PurePosixPath(rest[0]).name).name.lower()
    if prog in ("git", "git.exe"):
        check_git(rest[1:])
    elif prog in ("gh", "gh.exe"):
        check_gh(rest[1:])


# --- files --------------------------------------------------------------------


def resolve(path_str: str) -> Path:
    p = Path(os.path.expanduser(path_str))
    if not p.is_absolute():
        p = project_dir() / p
    return p.resolve()


def check_write_path(path_str: str, tool: str) -> None:
    if not path_str:
        block(f"{tool}: missing file path.")
    root = project_dir()
    target = resolve(path_str)
    try:
        rel = target.relative_to(root)
    except ValueError:
        block(f"G4: {tool} outside the repository is not allowed ({path_str}).")
    parts = rel.parts
    if parts and parts[0] in PROTECTED_DIRS:
        block(f"G4: {parts[0]}/ is protected; the human changes it through a PR.")
    if rel.as_posix() in PROTECTED_FILES:
        block(f"G4: {rel.as_posix()} decides the target org; the human changes it.")
    if SECRET_PATH.search(" " + rel.as_posix()):
        block("G4: key and .env files are off limits.")
    if not parts or parts[0] not in WRITABLE_DIRS:
        block(
            f"G4: agents write only {', '.join(d + '/' for d in WRITABLE_DIRS)} "
            f"({rel.as_posix() or '.'} is changed by the human through a PR)."
        )


def check_read_path(path_str: str, tool: str) -> None:
    if path_str and SECRET_PATH.search(" " + str(path_str).replace("\\", "/")):
        block(f"G4: {tool} of CLI auth files, keys or .env files is not allowed.")


# --- entry point --------------------------------------------------------------


def evaluate(event: dict) -> None:
    tool = event.get("tool_name")
    data = event.get("tool_input") or {}
    if not isinstance(tool, str) or not isinstance(data, dict):
        block("Malformed hook input.")

    if tool in ("Bash", "PowerShell"):
        check_shell(data.get("command"))
    elif tool in WRITE_TOOLS:
        check_write_path(data.get("file_path") or data.get("notebook_path") or "", tool)
    elif tool in READ_TOOLS:
        target = data.get("file_path") or data.get("path") or ""
        if tool == "Glob":
            target = f"{target} {data.get('pattern') or ''}"
        check_read_path(target, tool)
    elif tool.startswith("mcp__"):
        if MCP_SALESFORCE.search(tool) and MCP_WRITE_WORDS.search(tool):
            block(f"G3: MCP tool {tool} can change an org; not allowed.")


def read_event() -> dict:
    """Claude Code sends UTF-8 JSON. Read bytes: on Windows the default stdin encoding is the
    ANSI code page, which corrupts paths such as 'Área de Trabalho'."""
    raw = sys.stdin.buffer.read()
    return json.loads(raw.decode("utf-8-sig") or "{}")


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    try:
        event = read_event()
        if not isinstance(event, dict):
            block("Malformed hook input.")
        evaluate(event)
    except Blocked as exc:
        print(f"[guard_sf] BLOCKED: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # fail closed on any bug
        print(f"[guard_sf] BLOCKED: guard error ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
