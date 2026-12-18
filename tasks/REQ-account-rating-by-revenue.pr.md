## What and why

**Business rule:** Accounts with AnnualRevenue of 1,000,000 or more have Rating = Hot; all other accounts, including those with no AnnualRevenue, have Rating = Cold. The rule is applied every time an account is created or updated.

Source: written requirement, confirmed by a person on 2026-12-18T21:55:47+00:00 · severity **medium** · kind **code**

Set Account.Rating to Hot or Cold from AnnualRevenue on every insert and update, and make the existing Task-per-Account creation bulk-safe so 200 Accounts can be inserted in one operation.

<details><summary>Approach</summary>

Extend the existing AccountTrigger (no second trigger on Account) and put the logic, including the routing, in a new `public with sharing class AccountTriggerHandler`.

1. Routing: the trigger keeps its name and event list, and its body is one unconditional statement: `AccountTriggerHandler.handle(Trigger.operationType, Trigger.new, Trigger.newMap);`. `public static void handle(TriggerOperation operation, List<Account> newAccounts, Map<Id, Account> newAccountsById)` routes BEFORE_INSERT and BEFORE_UPDATE to setRating and AFTER_INSERT to createTasks. Any other operation does nothing and must not touch the collections, which are null on delete events. `if` blocks in the trigger were rejected: Code Analyzer reports pmd:AvoidLogicInTrigger.

2. Rating: `public static void setRating(List<Account> accounts)`, called by handle before insert and before update. Rating = 'Hot' when AnnualRevenue != null and AnnualRevenue >= 1000000, otherwise 'Cold'. The comparison is exact, with no rounding (human decision): the check-only validation showed that pipeline-dev stores 999,999.99 as entered, although the field is Currency(18, 0). It sets Rating in memory, with no SOQL or DML, on every save without comparing old values, so a Rating set by hand is always replaced. Threshold and values are named constants.

3. Tasks: the trigger called the @future method FutureTaskCreator.createFutureTask once per Account, which breaks the limit of 50 future calls at 200 records. Replace that loop with one call from handle to `@future public static void createTasks(Set<Id> accountIds)`, passing newAccountsById.keySet(). It builds one Task per id (WhatId = the Account, Subject = 'Task created in a future Method') and inserts the list once with `Database.insert(tasks, false, AccessLevel.USER_MODE)`. allOrNone=false keeps today's isolation between Tasks; log each failed SaveResult with System.debug(LoggingLevel.ERROR, ...). No callout=true: there is no callout.

TaskTrigger was read from the org by query (runs/account-rating-by-revenue/all-triggers.json), not retrieved. Its only logic runs on after update (FutureTaskCreator.handleTaskCheckboxUpdate), so inserting 200 Tasks in one DML triggers no logic there.

Decision: FutureTaskCreator is not modified. Making createFutureTask accept a list was rejected: it would bring the class's unrelated methods under the sharing, user-mode and coverage rules, and updateUserFlag in user mode could stop ordinary users' completed Tasks from updating User.Task_Done__c. createFutureTask is no longer called by AccountTrigger; removing it is outside this task.

Tests: rating-update tests may use @TestSetup Accounts. Tests that count Tasks insert their Accounts between Test.startTest and Test.stopTest, then query Tasks by WhatId. Always assert on re-queried records. Give bulk Accounts distinct names.

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | An Account inserted with AnnualRevenue = 1,000,000 is saved with Rating = Hot. | `AccountTriggerHandlerTest.insertAtThresholdIsHot` | ✅ passed |
| 2 | An Account inserted with AnnualRevenue above 1,000,000 is saved with Rating = Hot. | `AccountTriggerHandlerTest.insertAboveThresholdIsHot` | ✅ passed |
| 3 | An Account inserted with AnnualRevenue = 999,999 is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertJustBelowThresholdIsCold` | ✅ passed |
| 4 | An Account inserted with AnnualRevenue = 999,999.99 is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertWithCentsBelowThresholdIsCold` | ✅ passed |
| 5 | An Account inserted with no AnnualRevenue is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertWithoutRevenueIsCold` | ✅ passed |
| 6 | Updating an Account's AnnualRevenue from below 1,000,000 to 1,000,000 or more changes Rating from Cold to Hot. | `AccountTriggerHandlerTest.updateToThresholdOrAboveTurnsHot` | ✅ passed |
| 7 | Updating an Account's AnnualRevenue from 1,000,000 or more to below 1,000,000, or clearing it, changes Rating from Hot to Cold. | `AccountTriggerHandlerTest.updateBelowThresholdOrClearedTurnsCold` | ✅ passed |
| 8 | A Rating set by hand that contradicts the rule (including Warm) is replaced by the value from the rule when the Account is saved. | `AccountTriggerHandlerTest.manualRatingIsReplacedOnSave` | ✅ passed |
| 9 | Inserting 200 Accounts in one operation, with revenues on both sides of 1,000,000, saves all of them with the correct Rating and no governor limit error. | `AccountTriggerHandlerTest.bulkInsertSetsRating` | ✅ passed |
| 10 | Updating 200 Accounts in one operation so that their revenues cross 1,000,000 saves all of them with the correct Rating and no governor limit error. | `AccountTriggerHandlerTest.bulkUpdateCrossingThresholdSetsRating` | ✅ passed |
| 11 | Inserting 200 Accounts in one operation creates exactly one Task per Account (200 Tasks), each linked to its Account with Subject 'Task created in a future Method'. | `AccountTriggerHandlerTest.bulkInsertCreatesOneTaskPerAccount` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `classes/AccountTriggerHandler.cls` | dev-apex | create | handle routes by TriggerOperation; setRating applies the revenue rule in memory to the exact revenue; the @future createTasks inserts one Task per Account with a single DML in user mode. |
| `triggers/AccountTrigger.trigger` | dev-apex | modify | Replace the body, including the future call per record, with one unconditional call to AccountTriggerHandler.handle; no logic in the trigger. |
| `classes/AccountTriggerHandlerTest.cls` | dev-tests | create | Prove all 11 criteria (3 uses 999,999; 4 uses 999,999.99 and asserts stored AnnualRevenue 999,999.99 and Cold), plus taskFailureDoesNotBlockOthers: insert two Accounts, delete one before Test.stopTest, assert the survivor has one Task. |

Retrieved from `pipeline-dev` as the starting point: `triggers/AccountTrigger.trigger`, `classes/FutureTaskCreator.cls`

## Review

Independent reviewer: **approve** after 3 round(s). The task, plan, handler and test now agree on an exact comparison: 999,999.99 is Cold and 1,000,000 is Hot, with no rounding left in the code. This matches the round 2 validation, where the org stored 999,999.99 as entered, and it removes the mismatch between Rating and stored value. The round 2 minor finding is resolved because the ApexDoc statements about rounding are gone. All 11 criteria map to a test with a specific assertion. The current version has not been validated in the org, so the check-only validation must be re-run; the failed result on file is for the round 2 version.

Risks the planner noted:
- AnnualRevenue is a scale-0 field, so the UI may display a stored 999,999.99 as 1,000,000 while Rating is Cold, because Rating follows the stored value. The display was not verified.
- Existing Accounts keep their current Rating until they are next saved; there is no backfill.
- The Task insert now runs in user mode (it ran in system mode): a user who can create Accounts but lacks create access to Tasks would get no Task, only a logged error.
- As today, inserting Accounts from a future method or batch Apex fails, because the trigger calls an @future method and those contexts do not allow it. This task does not change that.
- If the org uses multiple currencies, AnnualRevenue is compared in each record's own currency, without conversion.
- Any Flow or other automation that sets Rating after the before trigger could override the rule; the tests would show it for active automation in the dev org.
- FutureTaskCreator.cls was retrieved but is not changed or needed by this plan. If it is committed, Code Analyzer scans all of force-app and may fail on its existing code (no sharing declaration, no user mode).

## Check-only validation in `pipeline-dev`

Job `0Afaj00000vnM09CAE` · Succeeded · 12 test(s) run · nothing was deployed.

| Class | Coverage | Floor |
|---|---|---|
| `AccountTriggerHandler` | 100.0% | 85% |
| `AccountTrigger` | 100.0% | 85% |

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/classes/AccountTriggerHandler.cls --source-dir force-app/main/default/triggers/AccountTrigger.trigger --source-dir force-app/main/default/classes/AccountTriggerHandlerTest.cls --test-level RunSpecifiedTests --tests AccountTriggerHandlerTest --target-org pipeline-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/classes/AccountTriggerHandler.cls --source-dir force-app/main/default/triggers/AccountTrigger.trigger --source-dir force-app/main/default/classes/AccountTriggerHandlerTest.cls --test-level RunSpecifiedTests --tests AccountTriggerHandlerTest --target-org <your-org>
   ```

---
Opened by the `/develop` pipeline. Guardrails: only `pipeline-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-account-rating-by-revenue.json`, `.plan.json`, `.review.json`, `.validation.json`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
