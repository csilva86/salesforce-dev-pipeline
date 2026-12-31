# CLAUDE.md — salesforce-dev-pipeline

This repository is an orchestrated development pipeline for Salesforce. Claude
Code subagents turn a gap (from an Org Assessment `gaps.json`) or a written
requirement into Apex, LWC or metadata, with tests, and stop at a pull request.
A human reviews, merges and deploys.

Design doc: "CSLLABS · Pipeline de desenvolvimento orquestrado (Claude Code)".

## ⚠️ Guardrails — read before doing anything

These rules are enforced by `.claude/hooks/guard_sf.py` (PreToolUse hook,
fails closed) and backed by the deny list in `.claude/settings.json`. If the
hook blocks a call, **do not look for a way around it**: report the block and
what you were trying to do.

| # | Rule | What it means in practice |
|---|------|---------------------------|
| **G1** | **Only the pipeline orgs** | Every `sf` command that touches an org names `--target-org pipeline-dev` (`devOrgAlias`) or, for a task whose `target_org` says so, an alias from `extraOrgAliases` in `pipeline.config.json` (today `agentforce-dev`, another login to the same Developer org as `pipeline-dev`, so the two are not isolated). Extra orgs get the same commands: reads and check-only validation. No default org, no other alias, no dev hub. |
| **G2** | **No real deploy** | Only `sf project deploy validate` (check-only) with `--test-level RunSpecifiedTests` or `RunLocalTests`, run through `scripts/validate_run.py`. `deploy start/quick/resume` are the human's job. |
| **G3** | **No data changes** | No `sf data create/update/delete/upsert/import`, no anonymous Apex (`sf apex run`), no `sf project delete`, no raw HTTP writes to Salesforce. Reads (`sf data query`) are fine. |
| **G4** | **Write only in the lane** | File tools write only `force-app/`, `tasks/` and `runs/`. Scripts, contracts, tests, CI and config change only through the human's PRs. Each subagent writes only its files of the plan; `scripts/check_scope.py` fails a run that touches anything else. Never read CLI auth (`.sf/`, `.sfdx/`), keys or `.env`. |
| **G5** | **A person approves** | Only tasks with `status: ready` are worked on; `needs-confirmation` tasks wait for the human to run `gaps_to_tasks.py confirm`. A confirmed task carries a fingerprint: if its criteria change, the run stops until the human runs `reopen` and `confirm` again. The pipeline commits and pushes only its own `pipeline/<TASK_ID>` branch, and only after the human says yes; it opens the PR, never merges it (the hook blocks pushes to `main`, force pushes, history rewrites and `gh pr merge`). |
| **G6** | **Tests prove it** | Each new Apex class has ≥ 85 % coverage from its own tests; every acceptance criterion maps to at least one test; CI (pytest, Code Analyzer, Jest, gitleaks) is green. |
| **G8** | **Never production** | Before a validation, `python scripts/check_org.py --alias <ORG>` reads the Organization record and refuses anything that is not a sandbox, a Developer Edition or a trial/scratch org; `validate_run.py` refuses an alias without an allowed gate from the last 7 days. |
| **G9** | **A client's work stays in the client's repository** | For a real client, the pipeline runs in the client's private construction repository, made by the human with `scripts/client_repo.py init` (blocked for agents) from a release tag. A salesforce-delivery client folder's `entrada/`, `privado/` and `entrega/` are sealed (`.claude/hooks/guard_client.py`). |
| **G7** | **Client data stays home** | Snapshots, reports and run logs are git-ignored. Never paste org data, usernames or IDs from a real client into commits, PRs or docs. |

Never run `sf org display` or `sf org list auth` (they print tokens), and never
print, store or commit credentials of any kind.

## Layout

```
.claude/hooks/guard_sf.py   guardrail hook (tests: tests/test_guard_sf.py)
.claude/settings.json       hook wiring + deny list
.claude/agents/             planner, dev-metadata, dev-apex, dev-lwc, dev-tests, reviewer (docs/agents.md)
.claude/skills/develop/     /develop orchestrator
contracts/task.schema.json  task contract (docs/tasks.md)
contracts/plan.schema.json  plan contract: files, owners, verification
contracts/review.schema.json review rounds: verdict, criteria, findings
scripts/check_scope.py      holds a run to its task, plan and review
scripts/review_rules.py     mechanical review checklist for Apex (docs/review.md)
scripts/validate_run.py     check-only validation in the dev org, coverage per class (docs/validation.md)
scripts/pr_body.py          the pull request text, from task, plan, review and validation
scripts/close_loop.py       proves a gap is met after deploy (tasks/<id>.closed.json)
scripts/gaps_to_tasks.py    gaps.json / requirement -> tasks, triage, validate
tasks/                      one JSON per task: tasks/<id>.json
force-app/                  Salesforce source (API 65.0)
tests/                      pytest: guard, task contract, repository invariants
docs/                       setup and design notes
pipeline.config.json        dev org alias, coverage floor, review rounds
```

## Commands

```bash
python -m pytest -q                                   # guardrail + repo tests
npm run test:unit                                     # LWC Jest tests
python scripts/gaps_to_tasks.py from-gaps <gaps.json> # gaps -> tasks/ (never overwrites)
python scripts/gaps_to_tasks.py validate              # check tasks/*.json
python scripts/check_scope.py <TASK_ID>               # the run touched only its plan
python scripts/check_org.py --alias <ORG>             # org gate before validating (G8)
python scripts/review_rules.py --task <TASK_ID>       # mechanical review checklist
python scripts/check_scope.py <TASK_ID> --reviewed    # ... and the reviewer approved
python scripts/validate_run.py <TASK_ID>              # check-only in pipeline-dev
python scripts/pr_body.py <TASK_ID>                   # tasks/<TASK_ID>.pr.md
python scripts/close_loop.py <TASK_ID> <results.json> # after deploy + re-assessment (docs/closed-loop.md)
sf code-analyzer run --workspace force-app --severity-threshold 3 --view table
```

## Tasks

Start runs with `/develop` (`.claude/skills/develop/SKILL.md`). Read `docs/tasks.md` and `docs/agents.md`. Work only on tasks whose `status` is `ready`. Never
change a task's `status`, `kind` or `acceptance` to make work fit; if a task
looks wrong, stop and tell the human. `not-for-pipeline` tasks are reported,
not built.

## Conventions

- **Talk to the human in the language they write in** (Carlos writes in
  Portuguese). Code, file contents, commit messages and docs stay in English.
- Windows: hooks and scripts read stdin as UTF-8 bytes and print UTF-8 (the
  repository lives under "Área de Trabalho"; the ANSI code page corrupts it).
  Keep the accented-path tests in `tests/test_guard_sf.py`.
- Never suggest a real deploy (`sf project deploy start`) of a branch that is
  not merged; real deploys happen from `main`, by the human.

- Code, comments, commit messages and docs in English.
- Apex: `with sharing`, `WITH USER_MODE` on SOQL, `AccessLevel.USER_MODE` on
  DML, no SOQL/DML in loops, bulk-safe for 200 records, no hardcoded IDs,
  bind variables only (no dynamic SOQL built from input).
- Tests: real asserts (`Assert.areEqual`, …), positive, negative and bulk
  (200 records) cases; `@TestSetup` for data; no `SeeAllData=true`.
- Pipeline development (this repository's own code) goes milestone by
  milestone: one branch, one PR, merged by the human. `main` is protected.

## Segundo Cérebro
- Domínio no Segundo Cérebro: salesforce
- Projeto no vault: [[Pessoal — Salesforce Dev Pipeline (Claude Code)]]
- Vault: `C:\Users\csilv\OneDrive\Área de Trabalho\Carlos\Conhecimentos\SegundoCerebroCarlos`
- Registre o trabalho com as skills: /nova-tarefa, /subtarefas, /documentar,
  /extrair-conhecimento (e /registrar-estudo quando fizer sentido).
  Tarefas deste projeto devem ter `projeto: "[[Pessoal — Salesforce Dev Pipeline (Claude Code)]]"`.
