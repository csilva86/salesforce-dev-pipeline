---
name: develop
description: Run the Salesforce dev pipeline for one task - from an Org Assessment gaps.json, a task id, or a written requirement - through planning, the developer subagents, the independent reviewer and a check-only validation in the dev org, ending in a pull request a person merges. Use when the user types /develop or asks to build a gap or requirement with the pipeline.
---

# /develop — the pipeline orchestrator

You coordinate the run; the subagents write and review. Read `CLAUDE.md`
(guardrails G1–G7) and `docs/tasks.md` first. The guard hook blocks what is
forbidden; do not look for ways around a block — report it.

Talk to the human in their language (Portuguese for Carlos); files stay in
English.

**You never:** run `gaps_to_tasks.py confirm`, edit a task's `status`, `kind`
or `acceptance`, write Salesforce source yourself, change a reviewer verdict,
deploy for real, touch data, merge a pull request, or commit and push anything
but the run's own `pipeline/<TASK_ID>` branch (and that only after the human
says yes in step 10).

## Usage

```
/develop <path to gaps.json>      # Org Assessment gaps -> tasks, then pick one
/develop <TASK_ID>                # an existing task, e.g. GAP-BR-07.2
/develop "<requirement text>"     # a written requirement -> task for the human to confirm
```

## 1. Get to one task

**gaps.json** — preview, then write only what the human picks:

```bash
python scripts/gaps_to_tasks.py from-gaps "<path>" --dry-run
python scripts/gaps_to_tasks.py from-gaps "<path>" --only <CHECK_ID> [<CHECK_ID> ...]
```

Show the table. Recommend `ready` tasks first, highest severity first, and ask
which one to build (one task per run).

**Written requirement** — draft `runs/<slug>/requirement.json` with `id`,
`text` (the human's exact words), `title`, `business_rule`, `area`,
`severity`, `kind` and **verifiable** `acceptance` criteria (things a test can
check, not wishes). Then:

```bash
python scripts/gaps_to_tasks.py from-requirement runs/<slug>/requirement.json
```

Show the task and **stop**: the human reviews it and runs
`python scripts/gaps_to_tasks.py confirm REQ-<slug>` in their own terminal.

**Task id** — read `tasks/<id>.json` and go on.

## 2. Check the task can start

- `ready` → continue. If `check_scope.py` later says the task changed after
  it was confirmed, stop: the human runs `reopen`, checks it and `confirm`s it.
- `needs-confirmation` → show `triage.reason`, ask the human to check the task
  and run `confirm` themselves; **stop**.
- `not-for-pipeline` → show the `recommendation` as a to-do for an admin;
  **stop**.

## 3. Branch

```bash
GIT_TERMINAL_PROMPT=0 git -c credential.interactive=never fetch origin
git status --porcelain            # only new files under tasks/ may show; otherwise stop and ask
git switch -c pipeline/<TASK_ID> origin/main   # new task files come along untracked
```

If the fetch fails or hangs for more than a minute, stop it and ask the human
to run `! git fetch origin` in this session (it may need their GitHub
sign-in), then continue.

## 4. Plan (with the org's real state)

Delegate to the **planner** subagent: "Plan task `<TASK_ID>`."

The task's org is its `target_org` field, or `pipeline-dev` when the task has
none (`<ORG>` below). It must be `devOrgAlias` or one of `extraOrgAliases` in
`pipeline.config.json`; the hook blocks any other.

If the planner answers `RETRIEVE: <Type:Name>, ...`, bring that metadata from
the task's org and call the planner again (at most twice):

```bash
sf project retrieve start --metadata <Type:Name list> --target-org <ORG>
```

If the retrieve finds nothing, the metadata does not exist in `<ORG>`:
**stop** and explain; the task does not match the org.

Then:

```bash
python scripts/check_scope.py <TASK_ID> --plan-only
```

If it fails, send the problems back to the planner (at most `reviewRounds`
rounds from `pipeline.config.json`). If the planner says the task cannot be
done within the rules, stop and report why. Show the human the plan's
summary, files and verification table.

## 5. Build

Delegate in this order, only to agents that have files in the plan, each with
"Implement your files of `tasks/<TASK_ID>.plan.json`.":

1. **dev-metadata**
2. **dev-apex**
3. **dev-lwc**
4. **dev-tests** (last: it tests what the others wrote)

## 6. Check locally

```bash
python scripts/check_scope.py <TASK_ID>
python scripts/review_rules.py --task <TASK_ID>
sf code-analyzer run --workspace force-app --severity-threshold 3 --view table
npm run test:unit
python scripts/gaps_to_tasks.py validate
```

For each failure, send the exact findings to the agent that owns the file
(the plan says which) and re-run the checks. At most `reviewRounds` rounds;
then stop and report what is still failing.

## 7. Review

Delegate to the **reviewer** subagent: "Review round `<n>` of task
`<TASK_ID>`." with the full output of
`python scripts/review_rules.py --task <TASK_ID>`. It returns one JSON round.

Append that round, unchanged, to `tasks/<TASK_ID>.review.json`
(`{"schema_version": 1, "task_id": "<TASK_ID>", "rounds": [...]}`; create the
file in round 1).

- `approve` → go to 8.
- a finding says the **task** is wrong (a criterion contradicts the business
  rule or the org) → **stop**: the human runs
  `python scripts/gaps_to_tasks.py reopen <TASK_ID>`, edits the task and
  confirms it again. You never edit the task.
- `changes` → send each finding to its `owner` (the planner first if the plan
  itself is wrong, then step 4's plan check), re-run step 6, and ask for the
  next round. After `reviewRounds` rounds of changes, **stop** and report the
  open findings: a person decides.

## 8. Gate

```bash
python scripts/check_scope.py <TASK_ID> --reviewed
```

## 9. Check-only validation in the task's org

```bash
python scripts/check_org.py --alias <ORG>
python scripts/validate_run.py <TASK_ID>
```

`check_org.py` is the org gate (G8): it shows the org's name, type and
whether it is a sandbox, and refuses production. If it refuses, stop and tell
the human: the pipeline never validates in production. It is valid for 7 days.

It deploys nothing: `sf project deploy validate` in `<ORG>` with the plan's
files, the plan's test classes and the coverage floor from
`pipeline.config.json`, and it writes `tasks/<TASK_ID>.validation.json`.

- exit 0, `passed` → go to 10.
- exit 1, `failed` → send each problem to the owner of the file (test
  failures and low coverage: `dev-tests`, or `dev-apex` when the code is
  wrong; component errors: the file's owner), then steps 6, 7 and 8 again — a
  changed run needs a new review round. Same `reviewRounds` limit; then stop.
- exit 2 → report the error and stop. If the org is not authenticated, the
  human runs `! sf org login web --alias <ORG>`; you never log in.

## 10. Pull request (only after the human says yes)

```bash
python scripts/pr_body.py <TASK_ID>
```

It prints the PR title and writes `tasks/<TASK_ID>.pr.md`. Show the human the
title, the criteria table and the coverage, and ask:
**"Posso fazer o commit, enviar a branch e abrir o PR?"** Wait for a clear yes.
Then:

```bash
git add force-app tasks/<TASK_ID>.json tasks/<TASK_ID>.plan.json tasks/<TASK_ID>.review.json tasks/<TASK_ID>.validation.json tasks/<TASK_ID>.pr.md
git commit -m "pipeline: <TASK_ID>"
GIT_TERMINAL_PROMPT=0 git push -u origin pipeline/<TASK_ID>
gh pr create --base main --head pipeline/<TASK_ID> --title "<title>" --body-file tasks/<TASK_ID>.pr.md
```

If `gh` is missing or not signed in, or the push asks for credentials, stop
and give the human the branch name and `tasks/<TASK_ID>.pr.md`: they push and
open the PR themselves.

Report the PR link. The human reviews, merges and deploys; CI runs on the PR.
