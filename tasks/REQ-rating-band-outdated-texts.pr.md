## What and why

**Business rule:** Whoever edits a revenue band in Setup is told that the band also sets the Rating saved on Accounts. The description of Account_Rating_Band__mdt stops saying that only the AgentRatingExplainer action reads the bands. It becomes: 'Revenue bands that define the Account Rating. An account belongs to the band with the highest minimum annual revenue at or below its own revenue; blank revenue, or revenue below every minimum, means the lowest band. AccountTrigger saves the Rating of the band on every Account insert and update, and the AgentRatingExplainer action explains it. Changing a band changes the rule at once, without a deploy; Accounts already saved change only when they are next saved.' The help texts of Rating__c and Min_Annual_Revenue__c give the same warning. The class comments of AgentCreateFollowupTaskTest and AccountAssistantUserPermissionTest stop saying that AccountTrigger creates Tasks in a future method, and say instead that Tasks are counted right before and after the action so that Tasks created asynchronously by other automation in the org are not counted. Only these texts change, plus the tests that prove them: no logic, band value, label, field type, permission or existing assertion changes.

Source: written requirement, confirmed by a person on 2026-12-27T18:14:43+00:00 · severity **low** · kind **metadata**

Update the description and two help texts of Account_Rating_Band__mdt and the header comments of two test classes, so they describe what AccountTrigger does today, with tests that prove the texts and the unchanged bands.

<details><summary>Approach</summary>

Metadata: in the object file replace only <description> with the exact text quoted in the task's business_rule. In Rating__c and Min_Annual_Revenue__c replace only <inlineHelpText> with the exact texts of criteria 1 and 2, each on one line without extra spaces. The <description> of the fields, Sort_Order__c, labels, types and the Hot and Cold records do not change.

Comments: in the header of AgentCreateFollowupTaskTest and AccountAssistantUserPermissionTest replace only the sentence that starts with 'AccountTrigger creates Tasks' (lines 4 and 5) with: 'Tasks are counted right before and after the action, never after Test.stopTest(), so that Tasks created asynchronously by other automation in the org are not counted.' Wrap it like the rest of the header. Nothing else in these two classes changes; the comment about an org that may have one future call per inserted account stays, as the task says.

Tests: add three methods to AccountRatingBandsTest and extend its header comment to mention them; existing tests and assertions stay as they are. (1) bandHelpTextsAreExact compares getDescribe().getInlineHelpText() of both fields with the complete expected texts. (2) taskTestCommentsAreCurrent reads the Body of the two classes from ApexClass (NamespacePrefix = NULL), asserts that both were found, collapses each run of whitespace and asterisks into one space, so that a line wrap cannot hide the sentence, and asserts that the forbidden sentence is absent, ignoring case. The literal is safe there because AccountRatingBandsTest is not one of the classes checked; it must not be written in either of those two. (3) configuredBandsAreUnchanged reads Account_Rating_Band__mdt.getAll(), not the replaceable AccountRatingBands.bands, and asserts that the keys are exactly Hot and Cold, with their Rating__c and minimums of 1,000,000 and 0.

Complexity: AccountRatingBandsTest is at about 28 (methods plus decisions, estimated) and ends at about 32, below the limit of about 40. Use one loop at most, in the source test, and no new helper.

Rejected: a new test class (AccountRatingBandsTest has room and the same subject); tests in AccountTriggerHandlerTest or AgentRatingExplainerTest (near the complexity limit); relying only on the existing AgentRatingExplainerTest.bandTypeAndRecordsExist for criterion 4 (that class is not changed by this plan). Apex cannot read the description of the type, so the reviewer compares it with the business rule. No exception is needed.

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | The help text of Account_Rating_Band__mdt.Rating__c is exactly: 'The Rating saved on every Account in this band when the Account is inserted or updated, written exactly as in the Account Rating picklist. A change applies at once, without a deploy; Accounts already saved change only when they are next saved.' | `AccountRatingBandsTest.bandHelpTextsAreExact` | ✅ passed |
| 2 | The help text of Account_Rating_Band__mdt.Min_Annual_Revenue__c is exactly: 'The lowest annual revenue that belongs to this band. An account with exactly this revenue is in the band. A change applies at once to every Account saved afterwards, without a deploy.' | `AccountRatingBandsTest.bandHelpTextsAreExact` | ✅ passed |
| 3 | The source of AgentCreateFollowupTaskTest and AccountAssistantUserPermissionTest no longer contains the sentence 'AccountTrigger creates Tasks in a future method'. | `AccountRatingBandsTest.taskTestCommentsAreCurrent` | ✅ passed |
| 4 | The configured bands do not change: there are exactly two, Hot with a minimum annual revenue of 1,000,000 and Cold with a minimum of 0. | `AccountRatingBandsTest.configuredBandsAreUnchanged` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `objects/Account_Rating_Band__mdt/Account_Rating_Band__mdt.object-meta.xml` | dev-metadata | modify | Replace the description with the exact text of the business rule: the bands also set the Rating saved by AccountTrigger. |
| `objects/Account_Rating_Band__mdt/fields/Rating__c.field-meta.xml` | dev-metadata | modify | Replace only the inline help text with the exact text of criterion 1. |
| `objects/Account_Rating_Band__mdt/fields/Min_Annual_Revenue__c.field-meta.xml` | dev-metadata | modify | Replace only the inline help text with the exact text of criterion 2. |
| `classes/AgentCreateFollowupTaskTest.cls` | dev-tests | modify | Correct the header comment about why Tasks are counted right before and after the action; no code change. |
| `classes/AccountAssistantUserPermissionTest.cls` | dev-tests | modify | Correct the header comment about why Tasks are counted right before and after the action; no code change. |
| `classes/AccountRatingBandsTest.cls` | dev-tests | modify | Add three tests: exact help texts, outdated sentence gone from the two test classes, configured bands unchanged. |

## Review

Independent reviewer: **approve** after 1 round(s). The description of Account_Rating_Band__mdt is identical to the text quoted in the business_rule: an exact full-text search matches it in both the metadata file and the task. It also agrees with AccountTrigger, AccountTriggerHandler and AccountRatingBands. Both help texts match criteria 1 and 2 exactly, and both test class headers carry the planned sentence. All four criteria are proven by the tests the plan names, judged by reading them; no test was run in this review. The git status given to me lists only the six planned files plus the task and plan. I had no diff tool, so I reviewed the current content of the files and did not compare them line by line with the previous commit to confirm that nothing else changed inside them.

Open minor notes:
- `force-app/main/default/classes/AccountAssistantUserPermissionTest.cls`: review_rules.py warns that this class has no 200-record case. This does not block: the class tests permission set access, the plan only corrects its header comment, and the 200-request case of the action is in AgentCreateFollowupTaskTest.bulkRequestsUseOneQueryAndOneDml.

Risks the planner noted:
- No test covers the description of Account_Rating_Band__mdt: the reviewer must compare it word for word with the business rule, and it is checked in the org with a read-only Tooling API query after the deploy.
- The descriptions of the two fields are not in the task and stay. The one of Rating__c still says 'Account Rating expected for accounts in this band', which is incomplete but not wrong.
- The help text test fails if someone edits a help text in Setup, or if the org has a translation of it in the language of the user who runs the tests.
- The source test needs both checked classes in the org without a namespace; an org that has only part of this repository fails it.
- configuredBandsAreUnchanged depends on the real Hot and Cold records, like existing tests; whoever changes the bands on purpose must update it too.

## Check-only validation in `agentforce-dev`

Job `0Afaj00000wPs8gCAC` · Succeeded · 30 test(s) run · nothing was deployed.

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/Account_Rating_Band__mdt.object-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Rating__c.field-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Min_Annual_Revenue__c.field-meta.xml --source-dir force-app/main/default/classes/AgentCreateFollowupTaskTest.cls --source-dir force-app/main/default/classes/AccountAssistantUserPermissionTest.cls --source-dir force-app/main/default/classes/AccountRatingBandsTest.cls --test-level RunSpecifiedTests --tests AccountRatingBandsTest --tests AgentCreateFollowupTaskTest --tests AccountAssistantUserPermissionTest --target-org agentforce-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/Account_Rating_Band__mdt.object-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Rating__c.field-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Min_Annual_Revenue__c.field-meta.xml --source-dir force-app/main/default/classes/AgentCreateFollowupTaskTest.cls --source-dir force-app/main/default/classes/AccountAssistantUserPermissionTest.cls --source-dir force-app/main/default/classes/AccountRatingBandsTest.cls --test-level RunSpecifiedTests --tests AccountRatingBandsTest --tests AgentCreateFollowupTaskTest --tests AccountAssistantUserPermissionTest --target-org <your-org>
   ```

---
Opened by the `/develop` pipeline. Guardrails: only `agentforce-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-rating-band-outdated-texts.json`, `.plan.json`, `.review.json`, `.validation.json`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
