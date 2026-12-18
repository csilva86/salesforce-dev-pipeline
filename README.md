# salesforce-dev-pipeline

An orchestrated Salesforce development pipeline built on **Claude Code
subagents**. It takes a gap found by
[Org Assessment](https://github.com/csilva86/org-assessment) (or a written
requirement), plans the change, writes Apex / LWC / metadata with tests, has a
read-only reviewer check it, validates it **check-only** against a Developer
org and opens a pull request. A human reviews, merges and deploys.

> Status: **M3 — Reviewer.** `/develop` takes a ready task through a planner,
> four developer subagents and an independent, read-only reviewer to local,
> checked and approved code. The check-only validation and the PR arrive in M4.

## Guardrails first

The agents run behind a PreToolUse hook, [`guard_sf.py`](.claude/hooks/guard_sf.py),
that blocks anything outside the pipeline's lane and fails closed:

| | Guardrail | Enforced by |
|---|---|---|
| G1 | Only the dev org alias (`pipeline-dev`), always named explicitly | hook |
| G2 | No real deploy — only `sf project deploy validate` with tests | hook + deny list |
| G3 | No data changes, no anonymous Apex, no metadata deletes | hook + deny list |
| G4 | Agents write only `force-app/`, `tasks/`, `runs/` — and only their files of the plan | hook + `check_scope.py` |
| G5 | Only `ready` tasks are worked on; a person confirms the rest and approves the PR | hook + schema |
| G6 | Tests prove it: a test per criterion, ≥ 85 % per new class, CI green | plan + `check_scope.py`, validation (M4), CI |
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

## From gap to task

```text
$ python scripts/gaps_to_tasks.py from-gaps tests/fixtures/gaps.sample.json --dry-run
TASK         KIND          STATUS              SEVERITY  TITLE
GAP-BR-05.1  admin-action  not-for-pipeline    high      At least 15 unused Salesforce (full) user licenses are avail
GAP-BR-07.2  metadata      ready               high      Opportunity.Loss_Reason__c has the values Price, Competitor,
...
would write 12 task(s): 4 ready, 5 need confirmation, 3 not for the pipeline.
```

Not every gap is code: licenses and limits go back to an administrator, and
anything ambiguous waits for a person. See [docs/tasks.md](docs/tasks.md).

## A run

```text
/develop GAP-BR-07.2
```

The planner writes `tasks/GAP-BR-07.2.plan.json` (files, owner agent, the
test for each acceptance criterion); `dev-metadata`, `dev-apex`, `dev-lwc` and
`dev-tests` write only their files; `check_scope.py`, Code Analyzer and Jest
check the result on a `pipeline/GAP-BR-07.2` branch; the read-only `reviewer`
approves or sends findings back to each file's owner. See
[docs/agents.md](docs/agents.md) and [docs/review.md](docs/review.md).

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
| Guardrails | pytest: hook, task/plan/review contracts, triage, scope and review gates, the review checklist against planted defects (Gate 2), agent wiring |
| Code Analyzer | `sf code-analyzer run` on `force-app`, fails on Moderate or worse |
| Jest | LWC unit tests with coverage |
| Secrets | gitleaks over the full history |

CI never authenticates to an org.

## Roadmap

| Milestone | Scope |
|---|---|
| M0 | Foundation: repo, guard hook + tests, CI |
| M1 | Task contract and triage (`gaps.json` → `tasks/*.json`) |
| M2 | Planner and developer subagents (local code only) |
| **M3** | Read-only reviewer — Gate 2: rejects planted bad code |
| M4 | Check-only validation in the dev org and PR via `gh` |
| M5 | Closed loop with a real gap, re-checked by Org Assessment |
| M6 | Showcase |

## License

MIT
