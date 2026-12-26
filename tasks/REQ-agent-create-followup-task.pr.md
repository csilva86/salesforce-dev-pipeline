## What and why

**Business rule:** A new invocable Apex action, AgentCreateFollowupTask (with sharing), creates one Task per request for the Agentforce account assistant. Inputs: accountId (required), subject (required), dueDate (optional), description (optional) and confirmed (required Boolean). It creates nothing unless confirmed is true, so the agent must ask the rep first. The Task belongs to the running user (OwnerId), is linked to the account (WhatId), has Status 'Not Started' and Priority 'Normal', and its ActivityDate is dueDate or, when blank, today + 3 days. It checks the account with a WITH USER_MODE query and inserts with AccessLevel.USER_MODE, allowing partial success so one bad request does not fail the others. Each response returns success, taskId and a one-sentence message. It changes no other record.

Source: written requirement, confirmed by a person on 2026-12-26T17:03:52+00:00 · severity **medium** · kind **code**

Add the invocable action AgentCreateFollowupTask, so the Agentforce account assistant can create a follow-up Task for the rep, in user mode and only after confirmation.

<details><summary>Approach</summary>

APEX. `public with sharing class AgentCreateFollowupTask`, `@InvocableMethod public static List<Response> create(List<Request> requests)`. Request { Id accountId; String subject; Date dueDate; String description; Boolean confirmed }; accountId, subject and confirmed are required=true. Response { Boolean success = false; Id taskId; String message }. All 9 invocable annotations have a literal label and description; the one of confirmed says the agent must ask the rep before setting it to true.

Per request, the first problem found decides the message, in this order: (1) null request or confirmed != true: the rep must confirm first; (2) blank accountId: account required; (3) blank subject, or raw length over 255; (4) dueDate before today (today is allowed); (5) no permission to create Tasks (Schema.sObjectType.Task.isCreateable()); (6) account not found or not accessible. Check 5 comes before 6 so a user without the permission gets that message.

Flow: collect the account Ids of requests that pass 1-5. If there are any and Account is accessible (describe), run one static query: SELECT Id FROM Account WHERE Id IN :accountIds WITH USER_MODE. Build one Task per valid request (OwnerId = UserInfo.getUserId(), WhatId, Subject, Status 'Not Started', Priority 'Normal', ActivityDate = dueDate or today + 3, Description), remembering its request position. If the list is not empty, call Database.insert(tasks, false, AccessLevel.USER_MODE) once, outside any loop. Map each SaveResult to its position: success with taskId, or success = false with the first error in a clear message. Catch DmlException around the insert and give every pending request a clear failure message. Return one response per request, in order; equal requests create one Task each.

TEST SEAM. `@TestVisible private static Date currentDate = Date.today();` is used for both the past-date check and the default. Criterion 1 has the literal date 2027-01-15, which would be refused as past once that day is over; its test sets currentDate to 2027-01-01. The default-date test does not replace it and compares with Date.today().addDays(3).

TESTS. Follow the helpers and patterns of AgentRatingExplainerTest: accounts in @TestSetup, at most 45 per transaction, DuplicateRuleHeader.allowSave = true; createUser at most once per test method and before any other DML; comment-stripped ApexClass.Body. Every negative case also asserts that no Task was created.
C4: blank, null, 256 characters, yesterday; boundaries 255 characters and today succeed.
C5: one call as a 'Standard User' with a private account, an unknown Id and an owned account; only the last succeeds, owned by that user.
C6: 'Minimum Access - Salesforce' user; first assert its profile's PermissionSet has PermissionsEditTask = false, then that the message is about creating tasks.
C7: scan the source for one static query (USER_MODE, bind, no literals), one Database.insert with AccessLevel.USER_MODE, no other DML and no dynamic SOQL; at run time the Account's SystemModstamp is unchanged.
C8: 200 requests mixing valid, unconfirmed, blank subject, past date and unknown account; unique subjects prove each taskId matches its position; Limits show 1 query and 1 DML statement.
Extra: a description over 32000 characters fails at insert while its neighbour succeeds (partial success); null request and blank accountId; when all requests are invalid, no query and no DML run.

REJECTED: a Flow (task decision); a permission set (not requested); a shared helper with the other agent actions (refactor).

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | A request with confirmed = true, a readable accountId, subject 'Ligar sobre renovacao' and dueDate 2027-01-15 creates one Task with that Subject, WhatId = the account, OwnerId = the running user, Status = 'Not Started', Priority = 'Normal' and ActivityDate = 2027-01-15, and returns success = true with its taskId. | `AgentCreateFollowupTaskTest.confirmedRequestCreatesTask` | ✅ passed |
| 2 | A request without dueDate creates the Task with ActivityDate = today + 3 days. | `AgentCreateFollowupTaskTest.blankDueDateDefaultsToThreeDays` | ✅ passed |
| 3 | A request with confirmed = false or blank creates no Task and returns success = false with a message saying the rep must confirm first. | `AgentCreateFollowupTaskTest.unconfirmedRequestCreatesNothing` | ✅ passed |
| 4 | A request with a blank subject, a subject longer than 255 characters, or a dueDate before today creates no Task and returns success = false with a message naming the problem. | `AgentCreateFollowupTaskTest.invalidSubjectOrDueDateIsRefused` | ✅ passed |
| 5 | A request for an account the running user cannot read (private sharing, running as a standard user who does not own it), or an Id that does not exist, creates no Task and returns success = false with a message saying the account was not found or is not accessible, without an exception. | `AgentCreateFollowupTaskTest.unreadableOrUnknownAccountIsRefused` | ✅ passed |
| 6 | A user without permission to create Tasks gets success = false and a clear message, not an unhandled exception. | `AgentCreateFollowupTaskTest.userWithoutTaskPermissionGetsMessage` | ✅ passed |
| 7 | The account query uses WITH USER_MODE and bind variables only; the insert uses AccessLevel.USER_MODE; no other object is changed. | `AgentCreateFollowupTaskTest.accessIsInUserModeAndOnlyTasksChange` | ✅ passed |
| 8 | Calling the action with 200 requests in one transaction (some valid, some invalid) returns 200 responses in the same order, creates Tasks only for the valid ones, and uses one SOQL query and one DML statement without a governor limit error. | `AgentCreateFollowupTaskTest.bulkRequestsUseOneQueryAndOneDml` | ✅ passed |
| 9 | The @InvocableMethod and every @InvocableVariable have a non-empty label and description; the confirmed input's description says the agent must ask the rep before setting it to true. | `AgentCreateFollowupTaskTest.invocableAnnotationsAreDescribed` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `classes/AgentCreateFollowupTask.cls` | dev-apex | create | Bulk-safe invocable action that validates confirmed requests, checks the accounts and creates one Task per valid request in user mode with partial success. |
| `classes/AgentCreateFollowupTaskTest.cls` | dev-tests | create | Prove the nine criteria, plus insert failure with partial success, null request, blank account, boundary values and no query or DML when nothing is valid. |

## Review

Independent reviewer: **approve** after 1 round(s). The action follows the business rule and the plan: one user-mode query, one user-mode partial-success insert, no SOQL or DML in loops, and null-safe checks with the correct boundaries. All nine criteria map to tests with specific assertions, including negative, boundary and 200-request cases. This is a review by reading only: no test was executed, so the org-dependent assumptions (Account OWD Private, Minimum Access profile without Edit Tasks) remain for validation in agentforce-dev. Two minor findings, neither blocking.

Open minor notes:
- `force-app/main/default/classes/AgentCreateFollowupTask.cls`: The catch block uses e.getMessage(), which includes the technical 'Insert failed. First exception on row 0...' wrapper, so the message is less clear than the one from a SaveResult and is not one sentence.
- `force-app/main/default/classes/AgentCreateFollowupTaskTest.cls`: failedInsertDoesNotAffectOthers covers a failed SaveResult, but no test reaches the DmlException catch block of insertTasks. It is a small defensive branch and no criterion depends on it.

Risks the planner noted:
- The confirmed input is only a flag: Apex cannot prove that the rep was asked. The agent's instructions must also require the confirmation.
- The Task belongs to the running user. If the agent runs as a dedicated agent user instead of the rep, that user owns the Task and its access decides which accounts are found.
- Repeating a call creates another Task. The task asks for one Task per request, so duplicates are not detected.
- Criterion 5 needs the Account organization-wide default Private, the 'Standard User' profile and a free Salesforce license. Criterion 6 needs the 'Minimum Access - Salesforce' profile without the Edit Tasks permission; the permission was not checked in agentforce-dev, and the test asserts it.
- Task triggers, flows or validation rules in the org were not checked. They could add queries or DML to the counts of criterion 8, or reject the test Tasks.
- Not defined by the task and decided here: the order of the checks, a due date of today is accepted, and an insert error returns the text Salesforce gives, which may be technical or in the user's language.
- Users need access to the AgentCreateFollowupTask class, read access to Account and permission to create Tasks. The task asks for no permission set, so a person grants this after deploy.

## Check-only validation in `agentforce-dev`

Job `0Afaj00000wLG0LCAW` · Succeeded · 11 test(s) run · nothing was deployed.

| Class | Coverage | Floor |
|---|---|---|
| `AgentCreateFollowupTask` | 96.0% | 85% |

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/classes/AgentCreateFollowupTask.cls --source-dir force-app/main/default/classes/AgentCreateFollowupTaskTest.cls --test-level RunSpecifiedTests --tests AgentCreateFollowupTaskTest --target-org agentforce-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/classes/AgentCreateFollowupTask.cls --source-dir force-app/main/default/classes/AgentCreateFollowupTaskTest.cls --test-level RunSpecifiedTests --tests AgentCreateFollowupTaskTest --target-org <your-org>
   ```

---
Opened by the `/develop` pipeline. Guardrails: only `agentforce-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-agent-create-followup-task.json`, `.plan.json`, `.review.json`, `.validation.json`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
