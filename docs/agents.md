# Agents and the /develop run

```
/develop <gaps.json | TASK_ID | "requirement">
   │
   ├─ gaps_to_tasks.py ─────────► tasks/<id>.json         (triage; a person confirms what is unclear)
   ├─ git switch -c pipeline/<id> origin/main
   ├─ planner ──────────────────► tasks/<id>.plan.json    (RETRIEVE: → sf project retrieve start → planner again)
   │                                                       check_scope.py --plan-only
   ├─ dev-metadata ─┐
   ├─ dev-apex      ├───────────► force-app/main/default/**
   ├─ dev-lwc       │
   ├─ dev-tests ────┘
   ├─ check_scope.py · review_rules.py · Code Analyzer · Jest · validate   (fixes go back to the owner)
   ├─ reviewer (read-only) ─────► tasks/<id>.review.json   changes → owners → checks → next round (≤ 2)
   ├─ check_scope.py --reviewed                            (gate)
   ├─ validate_run.py ──────────► tasks/<id>.validation.json   check-only in pipeline-dev, coverage ≥ 85 %
   ├─ pr_body.py ───────────────► tasks/<id>.pr.md
   └─ "Posso abrir o PR?" ─► commit · push pipeline/<id> · gh pr create ──► the human merges and deploys
```

## Who does what

| Agent | Tools | Writes |
|---|---|---|
| `/develop` (orchestrator, main session) | everything, behind the guard hook | `tasks/`, `runs/` through the scripts; no Salesforce source |
| `planner` | Read, Grep, Glob, Write | `tasks/<id>.plan.json` |
| `dev-metadata` | Read, Grep, Glob, Write, Edit | `objects/**`, `permissionsets/*`, value sets, custom metadata |
| `dev-apex` | Read, Grep, Glob, Write, Edit | `classes/*.cls` (not tests), `triggers/*` |
| `dev-lwc` | Read, Grep, Glob, Write, Edit | `lwc/<name>/*` (not `__tests__`) |
| `dev-tests` | Read, Grep, Glob, Write, Edit | `classes/*Test.cls`, `lwc/<name>/__tests__/*` |
| `reviewer` | Read, Grep, Glob | nothing: returns a review round as JSON ([docs/review.md](review.md)) |

No subagent has a shell, so none of them can reach an org. Triage is a
script (`gaps_to_tasks.py`), not an agent: it is deterministic and tested.

## The org's real state

The planner never invents metadata that should already exist. When the plan
would modify a field, object or permission set that is not in `force-app/`,
it answers `RETRIEVE: <Type>:<Name>, ...`; the orchestrator runs
`sf project retrieve start --metadata ... --target-org pipeline-dev` and calls
it again, and the plan lists those files under `retrieved`. If the org does
not have them either, the run stops: the task does not match the org.

## The plan

`tasks/<id>.plan.json` ([schema](../contracts/plan.schema.json)) lists every
file, the agent that writes it, and how each acceptance criterion is verified
(an Apex or Jest test; a gap task's closed-loop criterion — "Org Assessment
check X reports met" — by re-running Org Assessment). Written requirements
have no closed loop: every criterion of theirs needs a test.

## Keeping the run in its lane

Three layers, from cheapest to strictest:

1. **Tool lists:** each subagent only has file tools.
2. **Guard hook:** file tools may write only `force-app/`, `tasks/` and
   `runs/`; no agent can change the scripts, contracts, tests, CI or config
   that judge it.
3. **`scripts/check_scope.py <id>`:** compares the branch with `origin/main`
   (committed, staged, unstaged and untracked) and fails on any file that is
   not in the plan, any planned file that was not written, a file given to the
   wrong agent, a profile or Flow, or a criterion without a test.
