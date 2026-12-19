## What and why

**Business rule:** Sales managers maintain account ratings. They get read and edit access to accounts through a permission set of their own, never through a profile.

Source: Org Assessment check `BR-01.1` (rule `BR-01`, gap `not_met`) · severity **medium** · kind **metadata**

Create the Account_Rating_Manager permission set with read and edit on Account, so sales managers get this access through a permission set and not a profile.

<details><summary>Approach</summary>

The gap evidence says Account_Rating_Manager does not exist (found: false), so it is created, not retrieved. The permission set (label 'Account Rating Manager', with a short description) has a single objectPermissions block for Account: allowRead and allowEdit true; allowCreate, allowDelete, viewAllRecords and modifyAllRecords false. It grants no field, system, app or other object permissions: the criteria ask only for object access. Apex tests query ObjectPermissions by Parent.Name = 'Account_Rating_Manager' and SobjectType = 'Account', with no test data or DML. accessIsLeastPrivilege covers the negative side: create, delete, view all and modify all are false. No 200-record case applies, because there is no Apex logic to bulk test; the TST-NO-BULK warning is expected. Rejected: adding field access to Account.Rating (not in the criteria, a person should decide it) and a System.runAs test with record DML (depends on the org's profiles and sharing, and proves no more than the permission record).

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | Permission set Account_Rating_Manager grants read and edit on Account. | `AccountRatingManagerPermissionTest.grantsReadAndEditOnAccount` | ✅ passed |
| 2 | Org Assessment check BR-01.1 reports met when the assessment is run again. | `BR-01.1` | after deploy: re-run the assessment |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `permissionsets/Account_Rating_Manager.permissionset-meta.xml` | dev-metadata | create | Permission set granting only read and edit on Account. |
| `classes/AccountRatingManagerPermissionTest.cls` | dev-tests | create | Prove the permission set grants read and edit on Account (grantsReadAndEditOnAccount) and nothing broader on it (accessIsLeastPrivilege). |

## Review

Independent reviewer: **approve** after 1 round(s). Account_Rating_Manager grants exactly read and edit on Account, with create, delete, view all and modify all off, and no other access. The planned test asserts both grants and a second test covers the negative side. The TST-NO-BULK warning is accepted: the change has no Apex logic or DML to run in bulk. This was a review by reading: the tests have not been run in this round. For the human: the permission set gives no field access to Account.Rating, and the existing AccountTriggerHandler.setRating overwrites any hand-set Rating on every insert and update, so this access alone may not let managers maintain ratings. The plan lists both risks; keep them in the PR text.

Open minor notes:
- `force-app/main/default/classes/AccountRatingManagerPermissionTest.cls`: accessIsLeastPrivilege does not check PermissionsViewAllFields, so a later change that grants View All Fields on Account would not fail the test. The current metadata does not grant it.

Risks the planner noted:
- The existing AccountTriggerHandler.setRating recalculates Rating from AnnualRevenue on every insert and update, so a rating a manager sets by hand is overwritten. This task does not change that; the business owner should confirm it is intended.
- The permission set does not grant field access to Account.Rating. Managers whose profile or other permission sets do not give edit on that field still cannot change it.
- The permission set is not assigned to anyone by this change; an admin assigns it to the sales managers after deploy. Record access still depends on sharing.
- Existing Account access granted by profiles is not removed, because profiles are outside the pipeline.

## Check-only validation in `pipeline-dev`

Job `0Afaj00000vnug9CAA` · Succeeded · 2 test(s) run · nothing was deployed.

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/permissionsets/Account_Rating_Manager.permissionset-meta.xml --source-dir force-app/main/default/classes/AccountRatingManagerPermissionTest.cls --test-level RunSpecifiedTests --tests AccountRatingManagerPermissionTest --target-org pipeline-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/permissionsets/Account_Rating_Manager.permissionset-meta.xml --source-dir force-app/main/default/classes/AccountRatingManagerPermissionTest.cls --test-level RunSpecifiedTests --tests AccountRatingManagerPermissionTest --target-org <your-org>
   ```
2. Close the loop in the Org Assessment repository: run `/run-assessment` with the requirements of project `demo-pipeline-loop` on that org. Check `BR-01.1` must come back **met**.
3. Record it here: `python scripts/close_loop.py GAP-BR-01.1 <path to the new results.json>` and commit `tasks/GAP-BR-01.1.closed.json`.

---
Opened by the `/develop` pipeline. Guardrails: only `pipeline-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/GAP-BR-01.1.json`, `.plan.json`, `.review.json`, `.validation.json`.
