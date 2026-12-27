## What and why

**Business rule:** AgentAccountSearch reads at most 2,000 accounts per transaction instead of 10,000, or fewer when the transaction has fewer query rows left, so that a bulk call keeps a wide margin under the 10 second CPU limit. A call with one request gives the same result as before, because it stops at the sixth match or reads at most five rows. When a bulk call reaches the limit, a request without a sixth match still gets the accounts found and the message that the search was too broad. Only the value of the limit and the comment that explains it change: the inputs, outputs, labels, descriptions, messages, query fields, order, sharing and user mode stay the same.

Source: written requirement, confirmed by a person on 2026-12-27T19:29:56+00:00 · severity **low** · kind **code**

Lower the row limit of AgentAccountSearch from 10,000 to 2,000 so that a bulk call keeps a wide margin under the 10 second CPU limit.

<details><summary>Approach</summary>

AgentAccountSearch.cls: change the initial value of the @TestVisible private static variable maxQueryRows from 10000 to 2000, and its doc comment to explain why (each row is compared with the text of every open request, about 0.5 ms per row with 200 requests, so the limit keeps a bulk call far from the 10 second CPU limit). The comment should say that the limit applies to one call of the action and is shared by its requests, because that is what the code does. Nothing else in the class changes: readMatches already takes the smaller of this limit and the query rows left, and buildResponse already gives the more-matches message priority over the too-broad one.

Why one request keeps its result: with 6 matches, the sixth row sets hasMore, so the too-broad message is not used even when the limit is reached; with 5 matches, 5 rows are fewer than the limit, so the search is complete. The new tests set maxQueryRows to 6, the smallest limit where both hold.

AgentAccountSearchTest.cls: add three test methods and leave every existing method, assertion, helper and setup record as it is. (1) defaultRowLimitIsTwoThousand asserts that AgentAccountSearch.maxQueryRows is 2000 without setting it first. (2) sixthMatchAtRowLimitIsNotTooBroad sets the limit to 6, searches 'Overflow' (6 accounts in the setup) and asserts the first 5 names in order, hasMoreMatches true, the more-matches message, and no too-broad message. (3) fiveMatchesUnderRowLimitAreComplete sets the limit to 6, searches 'Fivefold' (5 accounts) and asserts all 5 names in order, hasMoreMatches false, and no too-broad message.

Criteria 4 and 5 are already proven by the existing rowCapIsReportedAsTooBroad (limit of 3, two requests) and bulkRequestsUseOneQuery (200 distinct texts), so they get no duplicate tests. For criterion 6, the plan lists all 13 existing tests; the reviewer confirms in the diff that their assertions are unchanged.

Rejected: a test that inserts 2,000 accounts (slow, and proves no more than the lowered limit); a CPU time assertion (the task excludes it); moving the limit to custom metadata (not asked for); counting rows across several calls in one transaction (a logic change, and the task allows only the value and the comment to change).

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | The row limit of AgentAccountSearch is 2,000 by default. | `AgentAccountSearchTest.defaultRowLimitIsTwoThousand` | ✅ passed |
| 2 | With the limit lowered in a test to 6 rows, one request whose text matches more than 5 accounts returns the first 5 in name order, hasMoreMatches is true, and the message says there are more matches and does not say the search was too broad. | `AgentAccountSearchTest.sixthMatchAtRowLimitIsNotTooBroad` | ✅ passed |
| 3 | With the limit lowered in a test to 6 rows, one request whose text matches exactly 5 accounts returns all 5 in name order, hasMoreMatches is false, and the message does not say the search was too broad. | `AgentAccountSearchTest.fiveMatchesUnderRowLimitAreComplete` | ✅ passed |
| 4 | With the limit lowered in a test so that a bulk call reaches it, a request without a sixth match gets the message that the search was too broad and never the message that no account was found. | `AgentAccountSearchTest.rowCapIsReportedAsTooBroad` | ✅ passed |
| 5 | A call with 200 requests with different texts still uses one SOQL query, and each response has only the accounts that match its own text, in the order of the requests. | `AgentAccountSearchTest.bulkRequestsUseOneQuery` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.returnsMatchesOrderedWithAllFields` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.returnsFiveAndSaysThereAreMore` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.exactlyFiveMatchesAreComplete` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.noMatchReturnsMessage` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.blankOrShortTextRunsNoQuery` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.twoCharactersAfterTrimmingAreEnough` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.wildcardsAreMatchedLiterally` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.standardUserDoesNotSeePrivateAccounts` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.queryIsStaticAndInUserMode` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.bulkRequestsUseOneQuery` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.mixedRequestsKeepTheirPositions` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.rowCapIsReportedAsTooBroad` | ✅ passed |
| 6 | The existing tests of AgentAccountSearchTest still pass with their assertions unchanged. | `AgentAccountSearchTest.invocableAnnotationsAreDescribed` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `classes/AgentAccountSearch.cls` | dev-apex | modify | Set maxQueryRows to 2000 and explain the limit in its comment; change nothing else. |
| `classes/AgentAccountSearchTest.cls` | dev-tests | modify | Add three tests: the default limit, and one request with 6 and with 5 matches at a limit of 6. Existing tests stay unchanged. |

## Review

Independent reviewer: **approve** after 1 round(s). The limit is 2,000, only its value and comment changed in the class, and every criterion is mapped to a test with specific assertions. One minor note: the limit applies per call of the action, while the rule says per transaction. This review read the code and did not run the tests; the diff facts come from the orchestrator's git diff --stat.

Open minor notes:
- `force-app/main/default/classes/AgentAccountSearch.cls`: The business rule says at most 2,000 accounts per transaction, but the limit applies to each call of the action: several calls in one transaction can each read 2,000 rows while query rows remain. This behaviour existed before, the new comment describes it correctly, the plan lists it as a risk, and the task allows only the value and the comment to change.

Risks the planner noted:
- A bulk call whose texts together match 2,000 accounts or more may return incomplete results for some requests, with the too-broad message; before, this started at 10,000. The task accepts this.
- The limit applies to each call of the action, not to the whole transaction as the business rule says: a transaction that calls the action several times can read 2,000 rows each time, while query rows remain. The code already worked this way with 10,000, and changing it is outside the task.
- No test measures CPU time, so the margin rests on the measurement recorded in the task (about 1 s for the comparison loop with 2,000 rows and 200 requests).

## Check-only validation in `agentforce-dev`

Job `0Afaj00000wQmNlCAK` · Succeeded · 16 test(s) run · nothing was deployed.

| Class | Coverage | Floor |
|---|---|---|
| `AgentAccountSearch` | 100.0% | 85% |

<details><summary>Command</summary>

```
sf project deploy validate --source-dir force-app/main/default/classes/AgentAccountSearch.cls --source-dir force-app/main/default/classes/AgentAccountSearchTest.cls --test-level RunSpecifiedTests --tests AgentAccountSearchTest --target-org agentforce-dev --wait 30 --json
```

</details>

## After the merge (a person does this)

1. Deploy from `main` to the org you choose, with the same tests:
   ```
   sf project deploy start --source-dir force-app/main/default/classes/AgentAccountSearch.cls --source-dir force-app/main/default/classes/AgentAccountSearchTest.cls --test-level RunSpecifiedTests --tests AgentAccountSearchTest --target-org <your-org>
   ```

---
Opened by the `/develop` pipeline. Guardrails: only `agentforce-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-agent-search-row-cap.json`, `.plan.json`, `.review.json`, `.validation.json`.
