## What and why

**Business rule:** The existing permission set Account_Assistant_User gives the user who runs the Agentforce account assistant what the action AgentCreateFollowupTask needs: access to the Apex class, Read on Account and the Edit Tasks permission. The permission set was created by hand in agentforce-dev; its current definition is retrieved into this repository and completed, not replaced: every permission it already grants is kept. It follows least privilege: no create, edit or delete on Account, no View All or Modify All, and no administrative system permission. Assigning it to users stays a manual step.

Source: written requirement, confirmed by a person on 2026-12-26T17:43:00+00:00 · severity **medium** · kind **metadata**

Bring the permission set Account_Assistant_User into the repository and add the missing Edit Tasks permission, so its users can create Tasks with AgentCreateFollowupTask.

<details><summary>Approach</summary>

PERMISSION SET. The file retrieved from agentforce-dev already has the three agent classes, Read on Account and 14 field permissions. The only change is one block after objectPermissions: <userPermissions><enabled>true</enabled><name>EditTask</name></userPermissions>. Everything else stays exactly as retrieved. The action is `modify` because the file exists in the org, although it is new to git: the pull request will show the whole file as added.

TESTS. One new class, AccountAssistantUserPermissionTest, in the style of AccountRatingManagerPermissionTest.
C1 and C4 (classes): query SetupEntityAccess (Parent.Name, SetupEntityType = 'ApexClass') and match SetupEntityId with ApexClass by Name and NamespacePrefix = NULL. The class access needs this check: a direct call inside System.runAs does not enforce it.
C2 and C5: query the permission fields on PermissionSet.
C3: query ObjectPermissions for Account; Read is true, the five others are false.
C4 (fields): query FieldPermissions and require the 14 retrieved rows with the same read and edit values. Read only: Account.AnnualRevenue, Account.Industry, Account.Rating. Read and edit: Event.Description, Event.IsVisibleInSelfService, Event.Type, Event.WhatId, Event.WhoId, Task.ActivityDate, Task.Description, Task.IsVisibleInSelfService, Task.Type, Task.WhatId, Task.WhoId. A failure names the field that is missing or different.
C6: inside System.runAs(current user), insert a 'Minimum Access - Salesforce' user without a role and its PermissionSetAssignment (this avoids the mixed DML error). Only then, outside that block, insert the account with OwnerId = that user, because an owner needs Read on Account. Assert that the profile has no Edit Tasks and that the user's only assignment not owned by a profile is Account_Assistant_User. Call the action in System.runAs(user) with confirmed = true; assert success = true, exactly one Task created, OwnerId = the user and WhatId = the account.
C7: the same kind of user with no such assignment (asserted), calling with a confirmed request for an existing account owned by the running administrator; assert success = false, no taskId, the message about permission to create tasks, and no Task created. The action checks this permission before it looks at the account, so ownership does not affect the result.
AccountTrigger may create Tasks in a future method: count Tasks right before and after the action, before Test.stopTest() and outside runAs of the limited user. Create at most one user per test method, because the org may have a single free license. Insert accounts with DuplicateRuleHeader.allowSave = true, as AgentCreateFollowupTaskTest does.

REJECTED: a new permission set (the task completes the existing one); changing AgentCreateFollowupTask or its test (already merged, not needed); Edit on Account; removing the Event permissions the action does not use (the task keeps everything retrieved).

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | The permission set Account_Assistant_User is in force-app and grants access to the Apex class AgentCreateFollowupTask. | `AccountAssistantUserPermissionTest.grantsAccessToFollowupAction` | ✅ passed |
| 2 | Account_Assistant_User grants the Edit Tasks system permission (PermissionsEditTask = true). | `AccountAssistantUserPermissionTest.grantsEditTasks` | ✅ passed |
| 3 | Account_Assistant_User grants Read on Account and does not grant Create, Edit, Delete, View All Records or Modify All Records on Account. | `AccountAssistantUserPermissionTest.accountAccessIsReadOnly` | ✅ passed |
| 4 | Account_Assistant_User still grants access to the Apex classes AgentAccountSearch and AgentRatingExplainer, and every permission in the definition retrieved from agentforce-dev is kept. | `AccountAssistantUserPermissionTest.keepsRetrievedPermissions` | ✅ passed |
| 5 | Account_Assistant_User does not grant View All Data, Modify All Data, Manage Users, Customize Application or Author Apex. | `AccountAssistantUserPermissionTest.grantsNoAdministrativePermission` | ✅ passed |
| 6 | A user with the 'Minimum Access - Salesforce' profile and only this permission set assigned, calling AgentCreateFollowupTask with confirmed = true for an account that user owns, gets success = true and one Task is created, owned by that user and linked to the account. | `AccountAssistantUserPermissionTest.assignedUserCreatesTask` | ✅ passed |
| 7 | The same kind of user without the permission set gets success = false and no Task is created. | `AccountAssistantUserPermissionTest.unassignedUserCreatesNothing` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `permissionsets/Account_Assistant_User.permissionset-meta.xml` | dev-metadata | modify | Add the Edit Tasks user permission (EditTask) to the retrieved definition and keep everything else unchanged. |
| `classes/AccountAssistantUserPermissionTest.cls` | dev-tests | create | Prove what the permission set grants and does not grant, and that the action works for a minimum access user only with it. |

Retrieved from `agentforce-dev` as the starting point: `permissionsets/Account_Assistant_User.permissionset-meta.xml`

## Review

Independent reviewer: **approve** after 1 round(s). The permission set matches the business rule: per the supplied diff, EditTask is the only addition to the retrieved definition and nothing was removed. Account stays read-only and no administrative permission is granted. Each criterion maps to a test with specific assertions that would fail if the behaviour were wrong. This is a static review: nothing was run in the org, so the plan's open risks (a possible ActivitiesAccess dependency of EditTask, and whether Read on Account is enough to link a Task) remain for the check-only validation.

Open minor notes:
- `force-app/main/default/classes/AccountAssistantUserPermissionTest.cls`: The class has no 200-record case. Not blocking: this task adds only a permission set, with no record-processing logic, no criterion asks for bulk, and AgentCreateFollowupTaskTest.bulkRequestsUseOneQueryAndOneDml already covers 200 requests to the unchanged action.

Risks the planner noted:
- Edit Tasks is a general permission: users of this permission set can also create and edit Tasks outside the agent.
- Deploying replaces the permission set in the org with this file. A permission added by hand after the retrieve can be lost; compare with the org before the real deploy.
- Not checked in the org: Salesforce may require Access Activities (ActivitiesAccess) together with Edit Tasks. If the validation reports that dependency, stop and ask the human; do not add a permission the task does not name.
- Criterion 6 assumes that Read on Account is enough to link a Task to an account the user owns. If the validation shows otherwise, stop and report it; Edit on Account is forbidden by criterion 3.
- The user tests need the 'Minimum Access - Salesforce' profile without Edit Tasks and one free Salesforce license in agentforce-dev.
- check_scope.py cannot tell whether the retrieved file was changed, because it is untracked and always counts as changed. The reviewer must check that EditTask is the only addition and that nothing was removed.
- The permission set names three Apex classes, so they must exist in any org it is deployed to.

## Check-only validation in `agentforce-dev`

Job `0Afaj00000wLQEDCA4` · Succeeded · 7 test(s) run · nothing was deployed.

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/permissionsets/Account_Assistant_User.permissionset-meta.xml --source-dir force-app/main/default/classes/AccountAssistantUserPermissionTest.cls --test-level RunSpecifiedTests --tests AccountAssistantUserPermissionTest --target-org agentforce-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/permissionsets/Account_Assistant_User.permissionset-meta.xml --source-dir force-app/main/default/classes/AccountAssistantUserPermissionTest.cls --test-level RunSpecifiedTests --tests AccountAssistantUserPermissionTest --target-org <your-org>
   ```

---
Opened by the `/develop` pipeline. Guardrails: only `agentforce-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-agent-followup-task-access.json`, `.plan.json`, `.review.json`, `.validation.json`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
