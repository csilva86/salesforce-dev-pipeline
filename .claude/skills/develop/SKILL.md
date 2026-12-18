---
name: develop
description: Run the Salesforce dev pipeline for one task - from an Org Assessment gaps.json, a task id, or a written requirement - through planning, the developer subagents and the independent reviewer to local, checked and approved code on a pipeline branch. Use when the user types /develop or asks to build a gap or requirement with the pipeline.
---

# /develop — the pipeline orchestrator

You coordinate the run; the subagents write and review. Read `CLAUDE.md`
(guardrails G1–G7) and `docs/tasks.md` first. The guard hook blocks what is
forbidden; do not look for ways around a block — report it.

Talk to the human in their language (Portuguese for Carlos); files stay in
English.

**You never:** run `gaps_to_tasks.py confirm`, edit a task's `status`, `kind`
or `acceptance`, write Salesforce source yourself, change a reviewer verdict,
deploy, touch data, commit, push or work on `main`.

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

- `ready` → continue.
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

If the planner answers `RETRIEVE: <Type:Name>, ...`, bring that metadata from
the dev org and call the planner again (at most twice):

```bash
sf project retrieve start --metadata <Type:Name list> --target-org pipeline-dev
```

If the retrieve finds nothing, the metadata does not exist in `pipeline-dev`:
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
- `changes` → send each finding to its `owner` (the planner first if the plan
  itself is wrong, then step 4's plan check), re-run step 6, and ask for the
  next round. After `reviewRounds` rounds of changes, **stop** and report the
  open findings: a person decides.

## 8. Gate and report

```bash
python scripts/check_scope.py <TASK_ID> --reviewed
```

Tell the human, briefly:

- the task, the branch and the files changed (`git status --short`);
- the verification table (criterion → test) and the reviewer's summary;
- the check results;
- what is next: the check-only validation in `pipeline-dev` and the PR (M4).
  The human commits and pushes.

Leave the changes uncommitted on the pipeline branch.
