## What and why

**Business rule:** Creating an Account no longer creates the Task 'Task created in a future Method'. That Task is leftover demo code: it has no due date or description and clutters the rep's task list. AccountTriggerHandler loses the Task creation and its @future method, and AccountTrigger does not call FutureTaskCreator. The rating rule of AccountTriggerHandler stays exactly as it is: Rating is Hot when AnnualRevenue is 1,000,000 or more and Cold otherwise, on every insert and update. This replaces the last acceptance criterion of REQ-account-rating-by-revenue (one Task per new Account). TaskTrigger and FutureTaskCreator are not changed, because TaskTrigger still uses FutureTaskCreator.handleTaskCheckboxUpdate. Existing Tasks are not deleted.

Source: written requirement, confirmed by a person on 2026-12-26T23:16:32+00:00 · severity **low** · kind **code**

Remove the demo Task creation and its @future method from the Account trigger code, so saving an Account only applies the unchanged rating rule.

<details><summary>Approach</summary>

AccountTriggerHandler: delete TASK_SUBJECT, createTasks and handle. Keep setRating, its three constants and `with sharing` exactly as they are. Update the class comment, and the setRating comment only if it mentions removed code.

AccountTrigger: `trigger AccountTrigger on Account (before insert, before update)` with one unconditional statement, `AccountTriggerHandler.setRating(Trigger.new);`. Once the after insert branch is gone, handle would only route two events to one method and the other five events would do nothing. Rejected: keeping handle, whose newAccountsById parameter would be unused and whose `when else` branch would be dead or uncovered. Only AccountTrigger calls handle. Neither source, comments included, may contain Task creation, @future or FutureTaskCreator.

Target org: agentforce-dev has the original AccountTrigger, recorded on 2026-12-26 in the agent-account-search run. Its only logic is the FutureTaskCreator.createFutureTask loop, so replacing it loses nothing else. The handler and its test are new in that org. All three files must go together. FutureTaskCreator and TaskTrigger are neither changed nor retrieved.

AccountTriggerHandlerTest:
- Delete bulkInsertCreatesOneTaskPerAccount and taskFailureDoesNotBlockOthers, which prove the removed behavior. Keep the rating tests and update the class comment.
- Insert and update Accounts through helpers that set DMLOptions DuplicateRuleHeader.allowSave = true and optAllOrNone = true, as the Agent* tests do, because the target org may have duplicate rules.
- insertCreatesNoTask: insert one Account between startTest and stopTest; after stopTest assert zero Tasks with that WhatId.
- bulkInsertCreatesNoTaskOrFutureCall and bulkUpdateCreatesNoTaskOrFutureCall: 200 Accounts in one DML between startTest and stopTest. Assert the Limits.getFutureCalls() difference around the DML, read before stopTest, is 0. After stopTest assert zero Tasks for those Accounts. The update test changes AnnualRevenue on the 200 setup Accounts.
- updateBelowThresholdOrClearedTurnsCold: add a third Account updated to 999999.99.
- sourceHasNoTaskCreationOrFuture: read Body from ApexTrigger and ApexClass (NamespacePrefix = NULL), assert exactly one non-blank body each, then assert case-insensitively that neither contains the word Task, @future or FutureTaskCreator.
- followupActionLeavesOnlyItsTask: insert an Account and call AgentCreateFollowupTask.create with confirmed = true between startTest and stopTest. After stopTest assert success and exactly one Task with that WhatId, whose Id is the returned taskId. Counting after stopTest is essential: it would expose a Task created asynchronously.

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | Inserting one Account creates no Task related to it, checked after asynchronous work has finished. | `AccountTriggerHandlerTest.insertCreatesNoTask` | ✅ passed |
| 2 | Inserting 200 Accounts in one operation creates no Task related to them, makes no future call and raises no governor limit error. | `AccountTriggerHandlerTest.bulkInsertCreatesNoTaskOrFutureCall` | ✅ passed |
| 3 | Updating 200 Accounts in one operation creates no Task related to them and makes no future call. | `AccountTriggerHandlerTest.bulkUpdateCreatesNoTaskOrFutureCall` | ✅ passed |
| 4 | An Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertAtThresholdIsHot` | ✅ passed |
| 4 | An Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertAboveThresholdIsHot` | ✅ passed |
| 4 | An Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertJustBelowThresholdIsCold` | ✅ passed |
| 4 | An Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertWithCentsBelowThresholdIsCold` | ✅ passed |
| 4 | An Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertWithoutRevenueIsCold` | ✅ passed |
| 4 | An Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.updateToThresholdOrAboveTurnsHot` | ✅ passed |
| 4 | An Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.updateBelowThresholdOrClearedTurnsCold` | ✅ passed |
| 5 | A Rating set by hand that contradicts the rule (including Warm) is still replaced by the value from the rule when the Account is saved. | `AccountTriggerHandlerTest.manualRatingIsReplacedOnSave` | ✅ passed |
| 6 | Inserting 200 Accounts, and updating 200 Accounts so that their revenues cross 1,000,000, saves all of them with the correct Rating and no governor limit error. | `AccountTriggerHandlerTest.bulkInsertSetsRating` | ✅ passed |
| 6 | Inserting 200 Accounts, and updating 200 Accounts so that their revenues cross 1,000,000, saves all of them with the correct Rating and no governor limit error. | `AccountTriggerHandlerTest.bulkUpdateCrossingThresholdSetsRating` | ✅ passed |
| 7 | The source of AccountTrigger and AccountTriggerHandler contains no Task creation, no @future method and no reference to FutureTaskCreator. | `AccountTriggerHandlerTest.sourceHasNoTaskCreationOrFuture` | ✅ passed |
| 8 | Calling AgentCreateFollowupTask with confirmed = true for a newly inserted Account leaves exactly one Task on that Account: the one the action created. | `AccountTriggerHandlerTest.followupActionLeavesOnlyItsTask` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `classes/AccountTriggerHandler.cls` | dev-apex | modify | Remove createTasks (@future), TASK_SUBJECT and the handle routing; keep setRating and its constants unchanged; update the class comment. |
| `triggers/AccountTrigger.trigger` | dev-apex | modify | Listen only to before insert and before update, and call AccountTriggerHandler.setRating(Trigger.new) in one statement. |
| `classes/AccountTriggerHandlerTest.cls` | dev-tests | modify | Replace the two Task-creation tests with proofs of no Task and no future call, a source check and the follow-up action check; keep the rating tests and add 999,999.99 on update. |

## Review

Independent reviewer: **approve** after 1 round(s). The Task creation, its @future method and the handle routing are gone, and the rating rule still matches the business rule. By reading, every criterion has a test that would fail if the behaviour were wrong. The tests were not run in this review. One minor finding about outdated comments outside the plan.

Open minor notes:
- `force-app/main/default/classes/AgentCreateFollowupTaskTest.cls`: The class comment still says AccountTrigger creates Tasks in a future method, which this change makes untrue. AccountAssistantUserPermissionTest.cls line 4 says the same. The plan lists this as a known risk, and the tests do not depend on it.

Risks the planner noted:
- Deploying to agentforce-dev also turns on the rating rule there: every Account insert or update replaces its Rating with Hot or Cold. Accounts keep their current Rating until they are next saved.
- Existing Tasks with this subject are not deleted, and FutureTaskCreator.createFutureTask stays in the org as code AccountTrigger no longer calls.
- Any other active automation in agentforce-dev that creates Tasks or makes future calls when an Account is saved would make the new tests fail; that would be a finding outside this plan.
- AccountTriggerHandlerTest now needs AgentCreateFollowupTask in the target org. A later deploy to an org without that class, such as pipeline-dev if it is not there, must include it.
- Comments in the Agent* test classes and AccountAssistantUserPermissionTest still say that AccountTrigger creates Tasks in a future method. They become outdated but the tests do not depend on it, so they are left alone.
- The validation runs only AccountTriggerHandlerTest. The other Account tests in the org were written to work with or without the rating rule, but are not rerun here.

## Check-only validation in `agentforce-dev`

Job `0Afaj00000wMPftCAG` · Succeeded · 15 test(s) run · nothing was deployed.

| Class | Coverage | Floor |
|---|---|---|
| `AccountTriggerHandler` | 100.0% | 85% |
| `AccountTrigger` | 100.0% | 85% |

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/classes/AccountTriggerHandler.cls --source-dir force-app/main/default/triggers/AccountTrigger.trigger --source-dir force-app/main/default/classes/AccountTriggerHandlerTest.cls --test-level RunSpecifiedTests --tests AccountTriggerHandlerTest --target-org agentforce-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/classes/AccountTriggerHandler.cls --source-dir force-app/main/default/triggers/AccountTrigger.trigger --source-dir force-app/main/default/classes/AccountTriggerHandlerTest.cls --test-level RunSpecifiedTests --tests AccountTriggerHandlerTest --target-org <your-org>
   ```

---
Opened by the `/develop` pipeline. Guardrails: only `agentforce-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-account-insert-no-demo-task.json`, `.plan.json`, `.review.json`, `.validation.json`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
