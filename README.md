# salesforce-dev-pipeline

An orchestrated Salesforce development pipeline built on **Claude Code
subagents**. It takes a gap found by
[Org Assessment](https://github.com/csilva86/org-assessment) (or a written
requirement), plans the change, writes Apex / LWC / metadata with tests, has a
read-only reviewer check it, validates it **check-only** against a Developer
org and opens a pull request. A human reviews, merges and deploys.

> Status: **M0 — Foundation.** Repository, guardrail hook with tests and CI.
> The agents arrive in M1–M3.

## Guardrails first

The agents run behind a PreToolUse hook, [`guard_sf.py`](.claude/hooks/guard_sf.py),
that blocks anything outside the pipeline's lane and fails closed:

| | Guardrail | Enforced by |
|---|---|---|
| G1 | Only the dev org alias (`pipeline-dev`), always named explicitly | hook |
| G2 | No real deploy — only `sf project deploy validate` with tests | hook + deny list |
| G3 | No data changes, no anonymous Apex, no metadata deletes | hook + deny list |
| G4 | No writes to `.claude/`, `.github/`, config or outside the repo; no reading auth files | hook + deny list |
| G5 | The pipeline stops at a PR; a person approves | process |
| G6 | Tests prove it: ≥ 85 % per new class, CI green | CI (from M2) |
| G7 | Client data stays local (git-ignored) | `.gitignore` + gitleaks |

Examples of what the hook answers:

```text
$ sf project deploy start --source-dir force-app --target-org pipeline-dev
[guard_sf] BLOCKED: `sf project deploy start` is blocked. G2: real deploys are the human's job. Use `sf project deploy validate`.

$ sf data query --query "SELECT Id FROM Account" --target-org production
[guard_sf] BLOCKED: G1: only the dev org `pipeline-dev` may be targeted (got: production).

$ bash -c "sf apex run --file fix.apex"
[guard_sf] BLOCKED: Found `sf` in a place the guard cannot check (subshell, script, variable). Run each `sf` command directly.
```

`tests/test_guard_sf.py` runs the real hook against 100+ allowed and blocked
cases (Gate 1).

## Quick start

See [docs/setup.md](docs/setup.md). In short:

```bash
npm ci
python -m pip install -r requirements-dev.txt
python -m pytest -q
npm run test:unit
```

## CI

| Job | What it checks |
|---|---|
| Guardrails | pytest: hook behaviour and repository invariants |
| Code Analyzer | `sf code-analyzer run` on `force-app`, fails on Moderate or worse |
| Jest | LWC unit tests with coverage |
| Secrets | gitleaks over the full history |

CI never authenticates to an org.

## Roadmap

| Milestone | Scope |
|---|---|
| **M0** | Foundation: repo, guard hook + tests, CI |
| M1 | Task contract and triage (`gaps.json` → `tasks/*.json`) |
| M2 | Planner and developer subagents (local code only) |
| M3 | Read-only reviewer — Gate 2: rejects planted bad code |
| M4 | Check-only validation in the dev org and PR via `gh` |
| M5 | Closed loop with a real gap, re-checked by Org Assessment |
| M6 | Showcase |

## License

MIT
