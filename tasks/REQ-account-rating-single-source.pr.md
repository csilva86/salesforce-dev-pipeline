## What and why

**Business rule:** The revenue bands in the Custom Metadata type Account_Rating_Band__mdt are the only definition of the Account Rating rule. AccountTriggerHandler stops using its hardcoded 1,000,000 threshold and its Hot and Cold constants, and sets Rating from the bands. The logic that chooses a band lives in one Apex class, used by both AccountTriggerHandler and AgentRatingExplainer, so the Rating the trigger saves is always the Rating the agent explains. The choice is the one AgentRatingExplainer makes today: the band with the highest Min_Annual_Revenue__c at or below the revenue; blank revenue, or revenue below every minimum, uses the lowest band; on equal minimums the lower Sort_Order__c wins. When no bands are configured, the trigger leaves Rating as it is and the save succeeds. With today's bands (Hot from 1,000,000, Cold from 0) no saved Rating changes. The bands, the inputs, outputs and texts of AgentRatingExplainer, and AccountTrigger do not change.

Source: written requirement, confirmed by a person on 2026-12-26T23:37:42+00:00 · severity **medium** · kind **code**

Move the choice of the revenue band into one class, AccountRatingBands, used by AccountTriggerHandler and AgentRatingExplainer, so the Rating the trigger saves is always the one the agent explains.

<details><summary>Approach</summary>

New class `public with sharing class AccountRatingBands`: the only code that reads Account_Rating_Band__mdt or compares minimums. It takes over from AgentRatingExplainer, unchanged in behaviour, the @TestVisible static list `bands` (from getAll(), no SOQL) and the methods findBand, lowestMinimum and ranksAbove. Public API: `static Account_Rating_Band__mdt findBand(Decimal revenue)` (null when no bands are configured) and `static Boolean isBelowEveryMinimum(Decimal revenue)` (false for blank revenue or no bands).

AccountTriggerHandler: remove the three constants; setRating(List<Account>) keeps its signature and assigns band.Rating__c only when findBand returns a band. The source, comments included, must not contain the word 'Task' (existing test sourceHasNoTaskCreationOrFuture).

AgentRatingExplainer: remove the bands list and the three moved methods; explainAccount calls findBand. buildExplanation chooses its sentence with isBelowEveryMinimum(res.annualRevenue) instead of comparing with bandMinimumRevenue, because criterion 6 forbids comparing minimums there; the two conditions are equivalent. Annotations, inputs, outputs, texts and the account query do not change.

Tests: AccountRatingBands.bands is the only place to replace bands; statics persist through DML in the same test transaction, so they also reach the trigger. Replaced bands that are saved use Hot, Warm and Cold, which are Account Rating picklist values. Source tests strip comments; a type reference to Account_Rating_Band__mdt is allowed. Exact sentences are built with Decimal.format(), so they do not depend on the locale. The no-SOQL proof calls setRating directly with 200 Accounts in memory, so other automation of the org cannot disturb it.

Test layout: Code Analyzer reports a class whose total cyclomatic complexity reaches about 40, so the new tests are spread; no suppression. Totals below are estimates (methods plus decisions). (1) AccountTriggerHandlerTest, about 38: its existing tests plus only negativeRevenueIsColdOnInsertAndUpdate, which reuses its helpers. (2) New AccountTriggerRatingBandsTest, about 22: receives from it replacedBandsDecideRatingOnInsertAndUpdate, noBandsKeepsRatingOnInsertAndUpdate, ratingLogicMakesNoQueryFor200Accounts and standardUserWithoutBandAccessGetsRating, moves createStandardUser, assertNoBandAccess and newBand, and has its own small setup and DML helpers. (3) AccountRatingBandsTest, about 28: its current tests plus outputsAndSentencesAreExact and its helper assertExactResponse, moved from AgentRatingExplainerTest; it already compares the agent with the bands. (4) AgentRatingExplainerTest, about 38: its existing tests, with only the switch to AccountRatingBands.bands. Moved tests keep their names and assertions. Helpers left unused are removed.

Rejected: a shared test utility class (more change to existing tests); a separate class for the exact sentences (AccountRatingBandsTest has room); letting the trigger call AgentRatingExplainer (ties automation to an agent action); a SOQL query on the bands. No permission set change: class access is checked only on the invoked agent action. AccountTrigger and the band metadata do not change. No exception is needed.

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | With the configured bands, an Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, a negative one or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertAtThresholdIsHot` | ✅ passed |
| 1 | With the configured bands, an Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, a negative one or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertAboveThresholdIsHot` | ✅ passed |
| 1 | With the configured bands, an Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, a negative one or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertWithCentsBelowThresholdIsCold` | ✅ passed |
| 1 | With the configured bands, an Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, a negative one or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.insertWithoutRevenueIsCold` | ✅ passed |
| 1 | With the configured bands, an Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, a negative one or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.negativeRevenueIsColdOnInsertAndUpdate` | ✅ passed |
| 1 | With the configured bands, an Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, a negative one or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.updateToThresholdOrAboveTurnsHot` | ✅ passed |
| 1 | With the configured bands, an Account inserted or updated with AnnualRevenue of 1,000,000 or more is saved with Rating = Hot; with a lower AnnualRevenue, including 999,999.99, a negative one or none, it is saved with Rating = Cold. | `AccountTriggerHandlerTest.updateBelowThresholdOrClearedTurnsCold` | ✅ passed |
| 2 | With the bands replaced in a test by other ratings and minimums (for example Warm from 500,000), the Rating saved by the trigger on insert and on update follows the replaced bands. | `AccountTriggerRatingBandsTest.replacedBandsDecideRatingOnInsertAndUpdate` | ✅ passed |
| 3 | For the same Account and the same bands, configured or replaced, the Rating saved by the trigger equals the expectedRating of AgentRatingExplainer and matchesRule is true, including for blank revenue, revenue exactly at a minimum and revenue below every minimum. | `AccountRatingBandsTest.triggerAndAgentAgreeWithConfiguredBands` | ✅ passed |
| 3 | For the same Account and the same bands, configured or replaced, the Rating saved by the trigger equals the expectedRating of AgentRatingExplainer and matchesRule is true, including for blank revenue, revenue exactly at a minimum and revenue below every minimum. | `AccountRatingBandsTest.triggerAndAgentAgreeWithReplacedBands` | ✅ passed |
| 4 | When two bands have the same minimum, the trigger and AgentRatingExplainer both use the one with the lower Sort_Order__c. | `AccountRatingBandsTest.equalMinimumsUseLowerSortOrderInTriggerAndAgent` | ✅ passed |
| 5 | With no bands configured, inserting or updating an Account succeeds and its Rating stays as the user set it, including blank; AgentRatingExplainer still says that no rating bands are configured. | `AccountTriggerRatingBandsTest.noBandsKeepsRatingOnInsertAndUpdate` | ✅ passed |
| 5 | With no bands configured, inserting or updating an Account succeeds and its Rating stays as the user set it, including blank; AgentRatingExplainer still says that no rating bands are configured. | `AgentRatingExplainerTest.noBandsIsExplained` | ✅ passed |
| 6 | The source of AccountTriggerHandler and AgentRatingExplainer contains no revenue threshold and no 'Hot' or 'Cold' literal, and neither reads Account_Rating_Band__mdt or compares minimums itself: both call the shared class. | `AccountRatingBandsTest.callersHoldNoRatingRule` | ✅ passed |
| 7 | A Rating set by hand that contradicts the bands is still replaced when the Account is saved. | `AccountTriggerHandlerTest.manualRatingIsReplacedOnSave` | ✅ passed |
| 8 | Inserting 200 Accounts, and updating 200 Accounts so that their revenues cross a band minimum, saves all of them with the correct Rating, with no SOQL query made by the rating logic and no governor limit error. | `AccountTriggerHandlerTest.bulkInsertSetsRating` | ✅ passed |
| 8 | Inserting 200 Accounts, and updating 200 Accounts so that their revenues cross a band minimum, saves all of them with the correct Rating, with no SOQL query made by the rating logic and no governor limit error. | `AccountTriggerHandlerTest.bulkUpdateCrossingThresholdSetsRating` | ✅ passed |
| 8 | Inserting 200 Accounts, and updating 200 Accounts so that their revenues cross a band minimum, saves all of them with the correct Rating, with no SOQL query made by the rating logic and no governor limit error. | `AccountTriggerRatingBandsTest.ratingLogicMakesNoQueryFor200Accounts` | ✅ passed |
| 9 | A standard user without any permission on the Custom Metadata type who saves an Account gets the Rating from the bands. | `AccountTriggerRatingBandsTest.standardUserWithoutBandAccessGetsRating` | ✅ passed |
| 10 | AgentRatingExplainer keeps its inputs, outputs and explanation texts: for revenue at 1,000,000, at 999,999.99, blank and negative, and for a matching and a different current Rating, it returns the same values and sentences as before. | `AccountRatingBandsTest.outputsAndSentencesAreExact` | ✅ passed |
| 10 | AgentRatingExplainer keeps its inputs, outputs and explanation texts: for revenue at 1,000,000, at 999,999.99, blank and negative, and for a matching and a different current Rating, it returns the same values and sentences as before. | `AgentRatingExplainerTest.invocableAnnotationsAreDescribed` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `classes/AccountRatingBands.cls` | dev-apex | create | The only reader of the bands and the only code that chooses one: findBand, isBelowEveryMinimum and the replaceable bands list. |
| `classes/AccountTriggerHandler.cls` | dev-apex | modify | Drop the threshold and Rating constants; set Rating from AccountRatingBands.findBand and leave it as it is when there is no band. |
| `classes/AgentRatingExplainer.cls` | dev-apex | modify | Use AccountRatingBands instead of its own bands list and comparisons; inputs, outputs and texts stay the same. |
| `classes/AccountRatingBandsTest.cls` | dev-tests | create | Unit tests of the band choice; proof that trigger and agent agree with configured, replaced and tied bands, that neither caller holds the rule, and that the agent's outputs and sentences are exact. |
| `classes/AccountTriggerRatingBandsTest.cls` | dev-tests | create | Trigger tests about the source of the bands: replaced bands, no bands, no SOQL for 200 Accounts, and a standard user without access to the band type. |
| `classes/AccountTriggerHandlerTest.cls` | dev-tests | modify | Keep the existing tests and add only negative revenue on insert and update; the other new tests and their helpers move to AccountTriggerRatingBandsTest. |
| `classes/AgentRatingExplainerTest.cls` | dev-tests | modify | Replace bands through AccountRatingBands.bands; existing tests and assertions stay. The exact sentence test and its helper move to AccountRatingBandsTest. |

## Review

Independent reviewer: **approve** after 1 round(s). AccountRatingBands is the only code that reads or compares the bands. The trigger and the agent both call it, and the logic matches the business rule: inclusive minimums, blank or too-low revenue in the lowest band, ties by lower Sort_Order__c, no change without bands. All 10 criteria are proven by the tests the plan names. This was a static review: no tests were run and no git diff was available, so 'same as before' for the agent texts rests on the exact-sentence test, the retained tests and reading the current source. One minor finding, not blocking.

Open minor notes:
- `force-app/main/default/objects/Account_Rating_Band__mdt/Account_Rating_Band__mdt.object-meta.xml`: The type description still says the bands are read by the AgentRatingExplainer action. They now also decide the Rating the trigger saves, so someone editing them in Setup is not told of that effect. The plan lists this as a known risk, and the task keeps the metadata unchanged.

Risks the planner noted:
- Validation sends only the files of this plan: Account_Rating_Band__mdt, its fields and its Hot and Cold records must already be in agentforce-dev, or the classes do not compile or the tests of the configured bands fail.
- Whoever edits the bands in Setup changes the Rating of every Account saved afterwards, without a deploy; Accounts already saved keep their Rating until their next save.
- A band with a Rating__c that is not an Account Rating picklist value is now written by the trigger. If the org restricts that picklist the save can fail. The task leaves this unvalidated.
- If the bands are deleted or not deployed in an org, the trigger silently stops rating Accounts; it no longer falls back to Hot and Cold.
- Tests with the configured bands depend on the real Hot and Cold records, so changing them in the org breaks those tests; they must be updated together with the bands.
- The standard user test must first assert that the user's profile has no access to Account_Rating_Band__mdt (SetupEntityAccess of the profile's permission set). If the org grants that access to Standard User, the assertion fails and another profile is needed.
- The description of Account_Rating_Band__mdt says it is read by AgentRatingExplainer only; it stays outdated because the task keeps the band metadata unchanged.
- AccountTriggerHandlerTest and AgentRatingExplainerTest were already at about 37 and 38 before this task, so they end only about 2 below the complexity limit. Fixes must not add helpers or branches there; new tests of either subject belong in the other two test classes.

## Check-only validation in `agentforce-dev`

Job `0Afaj00000wMWhNCAW` · Succeeded · 45 test(s) run · nothing was deployed.

| Class | Coverage | Floor |
|---|---|---|
| `AccountRatingBands` | 100.0% | 85% |
| `AccountTriggerHandler` | 100.0% | 85% |
| `AgentRatingExplainer` | 100.0% | 85% |

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/classes/AccountRatingBands.cls --source-dir force-app/main/default/classes/AccountTriggerHandler.cls --source-dir force-app/main/default/classes/AgentRatingExplainer.cls --source-dir force-app/main/default/classes/AccountRatingBandsTest.cls --source-dir force-app/main/default/classes/AccountTriggerRatingBandsTest.cls --source-dir force-app/main/default/classes/AccountTriggerHandlerTest.cls --source-dir force-app/main/default/classes/AgentRatingExplainerTest.cls --test-level RunSpecifiedTests --tests AccountRatingBandsTest --tests AccountTriggerRatingBandsTest --tests AccountTriggerHandlerTest --tests AgentRatingExplainerTest --target-org agentforce-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/classes/AccountRatingBands.cls --source-dir force-app/main/default/classes/AccountTriggerHandler.cls --source-dir force-app/main/default/classes/AgentRatingExplainer.cls --source-dir force-app/main/default/classes/AccountRatingBandsTest.cls --source-dir force-app/main/default/classes/AccountTriggerRatingBandsTest.cls --source-dir force-app/main/default/classes/AccountTriggerHandlerTest.cls --source-dir force-app/main/default/classes/AgentRatingExplainerTest.cls --test-level RunSpecifiedTests --tests AccountRatingBandsTest --tests AccountTriggerRatingBandsTest --tests AccountTriggerHandlerTest --tests AgentRatingExplainerTest --target-org <your-org>
   ```

---
Opened by the `/develop` pipeline. Guardrails: only `agentforce-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-account-rating-single-source.json`, `.plan.json`, `.review.json`, `.validation.json`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
