# Real runs

Two runs on the author's Developer Edition org, from request to merged pull
request. Everything below is in the repository: each run's task, plan, review,
validation and pull request text live under `tasks/`.

## Run 1 — a written requirement (PR #7)

> *"Contas com receita anual a partir de 1 milhão são Hot; as demais, Cold.
> Tem que funcionar para 200 contas de uma vez."*

| | |
|---|---|
| Task | `REQ-account-rating-by-revenue`: 11 acceptance criteria, confirmed by a person |
| Plan | `AccountTriggerHandler` (new), `AccountTrigger` (retrieved from the org and changed), `AccountTriggerHandlerTest` |
| Review | 3 rounds: changes, approve, approve (after a criterion changed) |
| Validation | check-only in `pipeline-dev`: 12 tests, 11 criteria proven, 100 % coverage on the handler and the trigger |
| Result | PR #7, merged by a person |

What the run found that nobody had asked about:

- **An existing trigger would have broken the requirement.** The org already
  had an `AccountTrigger` that called an `@future` method once per account.
  At 200 accounts that is four times the limit of 50 future calls per
  transaction. The orchestrator found it with read-only queries, checked that
  nothing else called the method, and the plan made the task creation bulk-safe
  in a handler while leaving the unrelated `TaskTrigger` code untouched.
- **A criterion contradicted the org.** The reviewer noticed that
  `AnnualRevenue` is defined without decimals and questioned "999,999.99 is
  Cold". The person changed the criterion to follow the stored value; the
  check-only validation then proved the org stores the cents anyway, so the
  criterion went back to the original rule. The validation, not an opinion,
  settled it — before any pull request existed.
- **Two pipeline defects surfaced and were fixed** (M4.1, M4.2): the guard hook
  misread paths with accents on Windows, and the plan check demanded a
  re-assessment criterion that written requirements do not have.

## Run 2 — the closed loop (PRs #9 and #10)

| | |
|---|---|
| Gap | Org Assessment, project `demo-pipeline-loop`, check `BR-01.1`: *"The Account_Rating_Manager permission set grants read and edit on Account"* — **not_met**, the permission set did not exist |
| Task | `GAP-BR-01.1`, triaged as metadata, ready |
| Plan | `Account_Rating_Manager` permission set (dev-metadata) and `AccountRatingManagerPermissionTest` (dev-tests) |
| Review | approved in round 1 |
| Validation | check-only in `pipeline-dev`: 2 tests, both criteria proven |
| Deploy | by a person, after the merge (PR #9) |
| Re-assessment | `BR-01.1` **met**: "1 of 1 grant read, edit on Account." |
| Record | `tasks/GAP-BR-01.1.closed.json`, status `closed` (PR #10) |

The gap went from *not met* to *met* without anyone writing Salesforce code by
hand, and every step that changes something outside the repository — the
deploy, the merge, the approval of the requirements — was done by a person.
