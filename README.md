# salesforce-dev-pipeline

An orchestrated Salesforce development pipeline built on **Claude Code
subagents**. It takes a gap found by
[Org Assessment](https://github.com/csilva86/org-assessment) (or a written
requirement), plans the change, writes Apex / LWC / metadata with tests, has a
read-only reviewer check it, validates it **check-only** against a Developer
org and opens a pull request. A human reviews, merges and deploys.

> Status: **complete (M0–M7) and in use.** `/develop` takes a gap from Org Assessment,
> or a written requirement, through a planner, four developer subagents, an
> independent read-only reviewer and a check-only validation in a developer
> org, and opens a pull request with the evidence once you say yes. You merge
> and deploy; for a gap, Org Assessment runs again and it comes back **met**.

## Proven on a real org

| Run | From | Outcome |
|---|---|---|
| [PR #7](https://github.com/csilva86/salesforce-dev-pipeline/pull/7) | a written requirement: Account rating by revenue | 11 criteria, 12 tests, 100 % coverage; found an existing trigger that would break at 200 records |
| [PR #9](https://github.com/csilva86/salesforce-dev-pipeline/pull/9) · [PR #10](https://github.com/csilva86/salesforce-dev-pipeline/pull/10) | an Org Assessment gap: a missing permission set | built, validated, deployed by a person, and **met** on the next assessment |
| [PR #13](https://github.com/csilva86/salesforce-dev-pipeline/pull/13) | a written requirement: agent action that finds accounts by name | 9 criteria, 13 tests, 100 % coverage |
| [PR #15](https://github.com/csilva86/salesforce-dev-pipeline/pull/15) | a written requirement: agent action that explains an account's Rating | 11 criteria, 16 tests, 100 % coverage |
| [PR #16](https://github.com/csilva86/salesforce-dev-pipeline/pull/16) | a written requirement: agent action that creates a follow-up task | 9 criteria, 11 tests, 96 % coverage |
| [PR #17](https://github.com/csilva86/salesforce-dev-pipeline/pull/17) | a written requirement: permission set for the follow-up action | 7 criteria, 7 tests |
| [PR #18](https://github.com/csilva86/salesforce-dev-pipeline/pull/18) | a written requirement: no demo Task for each new Account | 8 criteria, 15 tests, 100 % coverage |
| [PR #19](https://github.com/csilva86/salesforce-dev-pipeline/pull/19) | a written requirement: trigger and agent read the same revenue bands | 10 criteria, 45 tests, 100 % coverage |
| [PR #20](https://github.com/csilva86/salesforce-dev-pipeline/pull/20) | a written requirement: correct outdated descriptions and comments | 4 criteria, 30 tests; texts only |

PRs #7 and #9 were validated through the alias `pipeline-dev`, the others
through `agentforce-dev`. Today both aliases are logins, with different users,
to the same Developer org. The full story of the first two runs, including
what went wrong and was fixed: [docs/runs.md](docs/runs.md). The evidence of
every run is in `tasks/`.

## What it built: an Agentforce account assistant

The runs from PR #13 on built the Apex behind an Agentforce employee agent for
sales reps. The agent itself was assembled by a person in Agentforce Builder.

| Action | Apex class | What it does |
|---|---|---|
| Find Accounts by Name | `AgentAccountSearch` | returns up to 5 accounts the rep is allowed to see |
| Create Follow-up Task | `AgentCreateFollowupTask` | creates a Task only when the agent reports the rep's confirmation |
| Explain Account Rating | `AgentRatingExplainer` | explains the Rating from the bands the Account trigger uses |

- **Source:** the Agent Script is in
  [`aiAuthoringBundles/Account_Assistant`](force-app/main/default/aiAuthoringBundles/Account_Assistant),
  copied from v3, the version active in the org on 2026-12-27. Changes made in
  the Builder have to be copied back by hand.
- **Access:** permission sets `Account_Assistant_User` (classes, objects and
  fields) and `Account_Assistant_Agent_Access` (the agent).
- **Not built by the pipeline:** `check_scope.py` does not accept agent files,
  and deploying the bundle from this repository has not been tested. Deploy
  files by name, not the whole `force-app`.

## Guardrails first

The agents run behind a PreToolUse hook, [`guard_sf.py`](.claude/hooks/guard_sf.py),
that blocks anything outside the pipeline's lane and fails closed:

| | Guardrail | Enforced by |
|---|---|---|
| G1 | Only the pipeline's org aliases (`pipeline-dev`, plus `extraOrgAliases` such as `agentforce-dev`), always named explicitly | hook |
| G2 | No real deploy — only `sf project deploy validate` with tests | hook + deny list |
| G3 | No data changes, no anonymous Apex, no metadata deletes | hook + deny list |
| G4 | Agents write only `force-app/`, `tasks/`, `runs/` — and only their files of the plan | hook + `check_scope.py` |
| G5 | Only `ready` tasks are worked on; the PR is opened only after you say yes, and merged only by you | hook + schema |
| G6 | Tests prove it: a test per criterion, ≥ 85 % per new class, CI green | plan + `check_scope.py`, validation (M4), CI |
| G7 | Client data stays local (git-ignored) | `.gitignore` + gitleaks |
| G8 | Never production: validation needs a recent org gate that found a sandbox, a Developer Edition or a trial org | `check_org.py` + `validate_run.py` |
| G9 | A client's work lives in the client's private repository; a client folder's original document, map and restored report are sealed | `client_repo.py` (human only) + [`guard_client.py`](.claude/hooks/guard_client.py) |

Examples of what the hook answers:

```text
$ sf project deploy start --source-dir force-app --target-org pipeline-dev
[guard_sf] BLOCKED: `sf project deploy start` is blocked. G2: real deploys are the human's job. Use `sf project deploy validate`.

$ sf data query --query "SELECT Id FROM Account" --target-org production
[guard_sf] BLOCKED: G1: only the pipeline orgs `pipeline-dev` may be targeted (got: production).

$ bash -c "sf apex run --file fix.apex"
[guard_sf] BLOCKED: Found `sf` in a place the guard cannot check (subshell, script, variable). Run each `sf` command directly.

$ git push origin main
[guard_sf] BLOCKED: G5: the pipeline pushes only pipeline/* branches; main is merged by a person.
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
approves or sends findings back to each file's owner; `validate_run.py` runs a
check-only deploy in the task's org (`pipeline-dev` by default) with the plan's tests and an 85 % coverage
floor per class; and, after you say yes, the pipeline pushes
`pipeline/GAP-BR-07.2` and opens the PR. See [docs/agents.md](docs/agents.md),
[docs/review.md](docs/review.md) and [docs/validation.md](docs/validation.md).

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
| M3 | Read-only reviewer — Gate 2: rejects planted bad code (reviewer eval: 4/4) |
| M4 | Check-only validation in the dev org and PR via `gh` (first real run: PR #7) |
| M5 | Closed loop with a real gap, re-checked by Org Assessment ([docs](docs/closed-loop.md), PRs #9–#10) |
| M6 | Showcase: [csllabs.com](https://csllabs.com/salesforce.html) and [docs/runs.md](docs/runs.md) |
| M7 | Extra org aliases for check-only validation: a task can name one as its `target_org` (PR #12). Not yet exercised with two different orgs |
| v1.0.0 | Engine of [salesforce-delivery](https://github.com/csilva86/salesforce-delivery): org gate (never production), client construction repository from a tag (`client_repo.py`), sealed client folders, `gaps.json` tested against the product's contract ([docs/client-mode.md](docs/client-mode.md)) |

## License

MIT
