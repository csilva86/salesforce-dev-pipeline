## What and why

**Business rule:** Revenue bands live in a new Custom Metadata type Account_Rating_Band__mdt (fields Rating__c text, Min_Annual_Revenue__c number, Sort_Order__c number) with two records: Hot from 1,000,000 and Cold from 0. A new invocable Apex action, AgentRatingExplainer (with sharing), receives an account Id and returns the account's current Rating, its AnnualRevenue, the expected Rating from the bands (the band with the highest Min_Annual_Revenue__c that is at or below the revenue; blank revenue means the lowest band), the minimum revenue of that band, whether the current Rating matches, and a one-sentence explanation. It reads the account in user mode (WITH USER_MODE). It changes no data.

Source: written requirement, confirmed by a person on 2026-12-26T02:54:48+00:00 · severity **medium** · kind **code**

Add the Account_Rating_Band__mdt revenue bands and the read-only invocable action AgentRatingExplainer, so the Agentforce assistant can explain an account's Rating.

<details><summary>Approach</summary>

METADATA. Public custom metadata type, all fields required: Rating__c Text(40), Min_Annual_Revenue__c Number(18,2), Sort_Order__c Number(3,0). Records, not protected: Hot (Rating Hot, 1000000, order 1) and Cold (Rating Cold, 0, order 2).

APEX. `public with sharing class AgentRatingExplainer`, `@InvocableMethod public static List<Response> explain(List<Request> requests)`. Request { Id accountId }. Response { Boolean found; String currentRating; Decimal annualRevenue; String expectedRating; Decimal bandMinimumRevenue; Boolean matchesRule; String explanation }. All 9 invocable annotations have a literal label and description; none states a threshold.

Flow: collect non-null Ids in a Set; if it is not empty and Account is accessible (describe), run one static query: SELECT Id, Rating, AnnualRevenue FROM Account WHERE Id IN :accountIds WITH USER_MODE. Return one response per request, in order, repeated Ids included. Null request, blank Id, unknown Id, unreadable account or no Account object access: found = false, matchesRule and the other values null, explanation says the account was not found or is not accessible. Missing field access still throws: hiding it would mislead.

Bands: Account_Rating_Band__mdt.getAll().values(), not SOQL (no query used, no metadata permission needed by the user), held in a @TestVisible private static List so a test can replace them. Choose the highest minimum at or below the revenue; on equal minimums the lower Sort_Order__c wins. Blank revenue, or revenue below every minimum (negative), uses the lowest band. With no bands: found = true, expected values and matchesRule null, and the explanation says no bands are configured.

Explanation: exactly one sentence with the revenue (or that it is blank), the band minimum, the expected Rating and the current Rating (or that it is blank), and whether they match. Amounts use Decimal.format(), without a currency symbol. Do not include the account name (it may contain periods). For negative revenue do not claim it reaches the minimum. No threshold or 'Hot'/'Cold' literal in the class.

TEST SEAM. The repository's AccountTrigger overwrites Rating, so a saved mismatch is not possible where it is deployed. Put the per-account logic in `@TestVisible private static Response explainAccount(Account acc)`, used by explain(). Criterion 5 passes it in-memory accounts (Warm, blank, Hot/Cold swapped, matching). It also calls explain() for a saved account and asserts that currentRating equals the re-read Rating and matchesRule equals (stored == expected), true with either trigger.

TESTS. At most 45 accounts inserted per transaction, setup included; DuplicateRuleHeader.allowSave = true. Follow the helpers and patterns of AgentAccountSearchTest (standard user, comment-stripped ApexClass.Body). Criteria 2-4 use saved accounts and the real metadata records. Criterion 7 replaces the bands with other ratings and minimums, and checks the source for numeric literals of 3+ digits and for 'Hot'/'Cold'. Criterion 9 checks the source (one static query, USER_MODE, bind, no literals, no dynamic SOQL, no DML) and that Limits.getDmlStatements() does not change. Criterion 10 sends 200 distinct Ids: 40 real, 160 built from the Account key prefix, never a full Id literal. Compare amounts with Decimal.format(), not fixed text.

REJECTED: updating Rating; refactoring AccountTriggerHandler to read the bands; a permission set (not requested).

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | The Custom Metadata type Account_Rating_Band__mdt exists with fields Rating__c, Min_Annual_Revenue__c and Sort_Order__c, and records Hot (Min_Annual_Revenue__c = 1000000) and Cold (Min_Annual_Revenue__c = 0). | `AgentRatingExplainerTest.bandTypeAndRecordsExist` | ✅ passed |
| 2 | For an account with AnnualRevenue = 1,000,000 the expected Rating is Hot and the band minimum is 1,000,000. | `AgentRatingExplainerTest.revenueAtThresholdExpectsHot` | ✅ passed |
| 3 | For an account with AnnualRevenue = 999,999.99 the expected Rating is Cold. | `AgentRatingExplainerTest.revenueJustBelowThresholdExpectsCold` | ✅ passed |
| 4 | For an account with no AnnualRevenue the expected Rating is Cold and the explanation says the revenue is blank. | `AgentRatingExplainerTest.blankRevenueExpectsColdAndSaysBlank` | ✅ passed |
| 5 | When the current Rating equals the expected Rating, matchesRule is true; when it differs (including a blank or Warm Rating), matchesRule is false and the explanation names both values. | `AgentRatingExplainerTest.matchesRuleComparesCurrentAndExpected` | ✅ passed |
| 6 | The explanation is one sentence that includes the account's revenue (or that it is blank), the band's minimum and the expected Rating. | `AgentRatingExplainerTest.explanationIsOneCompleteSentence` | ✅ passed |
| 7 | The thresholds come from Account_Rating_Band__mdt: no revenue threshold is hardcoded in the Apex class. | `AgentRatingExplainerTest.thresholdsComeFromMetadata` | ✅ passed |
| 8 | An Id of an account the running user cannot read, or an Id that does not exist, returns found = false and a message saying the account was not found or is not accessible, without an exception. | `AgentRatingExplainerTest.unreadableOrUnknownAccountIsNotFound` | ✅ passed |
| 9 | The account query uses WITH USER_MODE and bind variables only, and the action performs no DML. | `AgentRatingExplainerTest.queryIsInUserModeAndNoDmlRuns` | ✅ passed |
| 10 | Calling the action with 200 requests in one transaction returns 200 responses with at most one SOQL query on Account and no governor limit error. | `AgentRatingExplainerTest.bulkRequestsUseOneQuery` | ✅ passed |
| 11 | The @InvocableMethod and every @InvocableVariable have a non-empty label and description. | `AgentRatingExplainerTest.invocableAnnotationsAreDescribed` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `objects/Account_Rating_Band__mdt/Account_Rating_Band__mdt.object-meta.xml` | dev-metadata | create | Public custom metadata type that holds the revenue bands. |
| `objects/Account_Rating_Band__mdt/fields/Rating__c.field-meta.xml` | dev-metadata | create | Required Text(40): the Rating expected in the band. |
| `objects/Account_Rating_Band__mdt/fields/Min_Annual_Revenue__c.field-meta.xml` | dev-metadata | create | Required Number(18,2): the lowest annual revenue of the band, inclusive. |
| `objects/Account_Rating_Band__mdt/fields/Sort_Order__c.field-meta.xml` | dev-metadata | create | Required Number(3,0): display order, and tie-breaker for bands with the same minimum. |
| `customMetadata/Account_Rating_Band.Hot.md-meta.xml` | dev-metadata | create | Hot band: Rating Hot, minimum 1000000, sort order 1. |
| `customMetadata/Account_Rating_Band.Cold.md-meta.xml` | dev-metadata | create | Cold band: Rating Cold, minimum 0, sort order 2. |
| `classes/AgentRatingExplainer.cls` | dev-apex | create | Read-only, bulk-safe invocable action that compares an account's Rating with the one its revenue band expects and explains it in one sentence. |
| `classes/AgentRatingExplainerTest.cls` | dev-tests | create | Prove the eleven criteria, plus null request, blank and repeated Ids, no Account object access, negative revenue, equal minimums and no bands. |

## Review

Independent reviewer: **approve** after 1 round(s). Static review only, nothing compiled or run. The logic follows the business rule: inclusive minimum, blank revenue uses the lowest band, one USER_MODE query with a bind variable, no DML, thresholds read from Custom Metadata. Metadata values match the task, and each criterion has a test that would fail if the behaviour were wrong. Three minor notes, none blocking. The check-only validation still has to confirm that the tests pass in agentforce-dev, including that the 'Minimum Access - Salesforce' profile exists there.

Open minor notes:
- `force-app/main/default/classes/AgentRatingExplainer.cls`: Apex == on Strings ignores case, so a band configured as 'hot' would match a Rating of 'Hot'. This has no effect with the two records in this task.
- `force-app/main/default/classes/AgentRatingExplainerTest.cls`: The source scan finds only literals of 3 or more digits, so a threshold written as 10 * 10 or similar would pass the scan. The replaced-bands asserts in the same test still prove the behaviour.
- `force-app/main/default/classes/AgentRatingExplainerTest.cls`: userWithoutAccountAccessGetsNotFound depends on the 'Minimum Access - Salesforce' profile, and the plan says its existence in agentforce-dev was not checked. If it is missing, the Profile query throws and the test fails. No acceptance criterion depends on this test.

Risks the planner noted:
- Where the repository's AccountTrigger is deployed it overwrites Rating, so blank, Warm or mismatched Ratings cannot be saved. Criterion 5 proves them on in-memory accounts through a @TestVisible method; the end-to-end check only asserts consistency with the stored Rating.
- AccountTriggerHandler keeps its own hardcoded 1,000,000 threshold. If someone changes the bands in Custom Metadata, the trigger and this explanation will disagree until the trigger also reads the bands. That change is outside this task.
- The tests assert the two records and their values, so a later change to the bands in the org will make criteria 1 to 4 fail until the tests are updated.
- The org's AccountTrigger makes one future call per inserted account. Test transactions stay at 45 accounts or fewer; criterion 10 is about 200 requests, not 200 saved accounts.
- Criterion 8 needs the Account organization-wide default Private, the 'Standard User' profile and a free Salesforce license, all confirmed today. The extra case without Account access uses the 'Minimum Access - Salesforce' profile, whose existence in agentforce-dev was not checked.
- Not defined by the task and decided here: negative revenue uses the lowest band, sort orders are Hot 1 and Cold 2, and matchesRule is null (not false) when the account is not found or no bands exist.
- The agent's running user needs access to the AgentRatingExplainer class and read access to Account, Rating and AnnualRevenue. The task asks for no permission set, so a person grants it after deploy; without access to one of the fields the action fails with an error.

## Check-only validation in `agentforce-dev`

Job `0Afaj00000wKjfVCAS` · Succeeded · 16 test(s) run · nothing was deployed.

| Class | Coverage | Floor |
|---|---|---|
| `AgentRatingExplainer` | 100.0% | 85% |

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/Account_Rating_Band__mdt.object-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Rating__c.field-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Min_Annual_Revenue__c.field-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Sort_Order__c.field-meta.xml --source-dir force-app/main/default/customMetadata/Account_Rating_Band.Hot.md-meta.xml --source-dir force-app/main/default/customMetadata/Account_Rating_Band.Cold.md-meta.xml --source-dir force-app/main/default/classes/AgentRatingExplainer.cls --source-dir force-app/main/default/classes/AgentRatingExplainerTest.cls --test-level RunSpecifiedTests --tests AgentRatingExplainerTest --target-org agentforce-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/Account_Rating_Band__mdt.object-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Rating__c.field-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Min_Annual_Revenue__c.field-meta.xml --source-dir force-app/main/default/objects/Account_Rating_Band__mdt/fields/Sort_Order__c.field-meta.xml --source-dir force-app/main/default/customMetadata/Account_Rating_Band.Hot.md-meta.xml --source-dir force-app/main/default/customMetadata/Account_Rating_Band.Cold.md-meta.xml --source-dir force-app/main/default/classes/AgentRatingExplainer.cls --source-dir force-app/main/default/classes/AgentRatingExplainerTest.cls --test-level RunSpecifiedTests --tests AgentRatingExplainerTest --target-org <your-org>
   ```

---
Opened by the `/develop` pipeline. Guardrails: only `agentforce-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-agent-rating-explainer.json`, `.plan.json`, `.review.json`, `.validation.json`.
