## What and why

**Business rule:** A new invocable Apex action, AgentAccountSearch (with sharing), lets the Agentforce account assistant find accounts by name. It returns at most 5 accounts whose Name contains the search text, ordered by Name, with Id, Name, Industry, AnnualRevenue, Rating and Owner.Name. It runs in user mode (WITH USER_MODE), so the agent only sees accounts the running user can see. Each request gets its own response; requests are handled in bulk with one query. The invocable method, its inputs and outputs carry label and description texts that tell the agent when to use it.

Source: written requirement, confirmed by a person on 2026-12-26T02:54:45+00:00 · severity **medium** · kind **code**

Add the invocable Apex action AgentAccountSearch so the Agentforce account assistant can find up to 5 accounts by name, seeing only what the running user can see.

<details><summary>Approach</summary>

One new class, `public with sharing class AgentAccountSearch`, with `@InvocableMethod public static List<Response> search(List<Request> requests)`. Inner classes: Request { String searchText } and Response { List<Account> accounts (never null); Boolean hasMoreMatches; String message }, all @InvocableVariable. The method and every variable have a literal label and description; the method description says when the agent should use the action.

Flow: (1) Trim each text; null requests and texts under 2 characters get an empty list and a message asking for at least 2 characters. (2) Build a Set<String> of patterns from the valid texts: escape backslash first, then % and _, with a backslash, and wrap in %. (3) If the set is empty, run no query. (4) Otherwise run one static SOQL for loop: SELECT Id, Name, Industry, AnnualRevenue, Rating, Owner.Name FROM Account WHERE Name LIKE :patterns WITH USER_MODE ORDER BY Name, Id LIMIT :rowLimit. (5) Assign each row, in order, to every request whose trimmed text is contained in Name (containsIgnoreCase, literal). Keep 5 per request; a sixth match only sets hasMoreMatches. Stop reading when every valid request has a sixth match. (6) Return responses in request order, one per request.

Row limit: a global limit of 6 or 6 x requests is wrong, because a broad text could use up the rows of a narrow one. rowLimit is the smaller of a constant (10000) and the query rows left in the transaction. If the cap is reached, requests that do not yet have a sixth match must not claim 'no account was found' or a complete list: their message says the search was too broad to complete and asks for a more specific name. Expose the cap as a @TestVisible private static variable so a test can lower it.

Messages: no match says no account was found; matches list each account name with its owner name, so the owner reaches the agent even if the relationship field is not rendered from the record; more than 5 matches says there are more and suggests refining the text.

Tests: do not assume AccountTrigger exists in agentforce-dev; use values valid with or without it (for example AnnualRevenue 5000000 with Rating Hot). Insert accounts with DuplicateRuleHeader.allowSave = true, and use distinctive name prefixes. Criteria 7 and 9 read the class source (SELECT Body FROM ApexClass WHERE Name = 'AgentAccountSearch' AND NamespacePrefix = null) because Apex has no describe for invocable annotations. Criterion 9 checks every annotation for non-empty label and description and checks the annotation counts, so it cannot pass on zero matches.

Rejected: SOSL (word match, not contains); one query per request (breaks bulk); Database.queryWithBinds (static SOQL is enough); a separate top-level result class (List<Account> is a supported invocable type and needs no extra files). A user without object or field access gets the user-mode QueryException, which is not swallowed: hiding it as 'no account found' would mislead.

</details>

## Acceptance criteria and proof

| # | Criterion | Verified by | Result |
|---|---|---|---|
| 1 | A request with search text 'Acme' returns the accounts whose Name contains 'Acme' (case-insensitive), ordered by Name, with Id, Name, Industry, AnnualRevenue, Rating and Owner name filled. | `AgentAccountSearchTest.returnsMatchesOrderedWithAllFields` | ✅ passed |
| 2 | When more than 5 accounts match, exactly 5 are returned and the response says there are more matches. | `AgentAccountSearchTest.returnsFiveAndSaysThereAreMore` | ✅ passed |
| 3 | A request whose search text matches no account returns no accounts and a message saying no account was found. | `AgentAccountSearchTest.noMatchReturnsMessage` | ✅ passed |
| 4 | A request with blank search text, or text shorter than 2 characters after trimming, returns no accounts and a message asking for at least 2 characters; no query is run for it. | `AgentAccountSearchTest.blankOrShortTextRunsNoQuery` | ✅ passed |
| 5 | The characters % and _ in the search text are matched literally, not as wildcards. | `AgentAccountSearchTest.wildcardsAreMatchedLiterally` | ✅ passed |
| 6 | A user without read access to an account (private sharing, running as a standard user who does not own it) does not get that account in the results. | `AgentAccountSearchTest.standardUserDoesNotSeePrivateAccounts` | ✅ passed |
| 7 | The SOQL query uses WITH USER_MODE and bind variables only (no dynamic SOQL built from the input). | `AgentAccountSearchTest.queryIsStaticAndInUserMode` | ✅ passed |
| 8 | Calling the action with 200 requests in one transaction returns 200 responses, each with the matches for its own search text, using a single SOQL query and no governor limit error. | `AgentAccountSearchTest.bulkRequestsUseOneQuery` | ✅ passed |
| 9 | The @InvocableMethod and every @InvocableVariable have a non-empty label and description. | `AgentAccountSearchTest.invocableAnnotationsAreDescribed` | ✅ passed |

## Files

| File | Agent | Action | Purpose |
|---|---|---|---|
| `classes/AgentAccountSearch.cls` | dev-apex | create | Invocable action: bulk account search by name in user mode, at most 5 results per request, with agent-facing labels, descriptions and messages. |
| `classes/AgentAccountSearchTest.cls` | dev-tests | create | Prove the nine criteria, plus the edges: exactly 5 matches, null request, backslash in the text, quote injection text and the row cap message. |

## Review

Independent reviewer: **approve** after 2 round(s). The test edits did not weaken any proof, and two of them close round 1 gaps (all three Ids compared; mixed requests checked by position). The setup now inserts 42 accounts and the sharing test 1 more, below the 50 future calls per transaction. Each of the nine criteria has a specific test that would fail if the behaviour were wrong. This is from reading the code only: no test has yet passed in agentforce-dev, and the validation file is from the failed attempt. The next validation must still confirm that the Account default is Private, that the 'Standard User' profile and a license are available, that the ApexClass Body is readable, and that the org's own Account trigger and its future calls do not change the test data or fail in the tests. The files are untracked, so I could not confirm by diff that AgentAccountSearch.cls is unchanged; I reviewed it in full again.

Open minor notes:
- `force-app/main/default/classes/AgentAccountSearch.cls`: Carried over from round 1. Each row is compared with every open search. One very broad text plus 199 narrow ones, up to the 10,000-row cap, is about 2 million comparisons and could use a large part of the 10 s CPU limit. This was not measured; the bulk test reads only 20 rows, so it does not exercise this case. Typical agent calls are far below it.
- `force-app/main/default/classes/AgentAccountSearch.cls`: Carried over from round 1. Requests share one row cap, so a very broad text can leave a narrow request in the same transaction with missing matches. The plan accepts this and the response says the search was too broad, but the person approving the PR should know.

Risks the planner noted:
- Criterion 6 needs the Account org-wide default to be Private in agentforce-dev, which was not checked. The test must assert Organization.DefaultAccountAccess = 'None' first, with a clear message, and never skip silently. If the org is Public, validation fails until a person changes the sharing default or the criterion; the pipeline does not change it.
- The sharing test creates a user with the 'Standard User' profile: it needs a free Salesforce license, an English profile name, and read access to the Account fields in agentforce-dev.
- The agent's running user needs access to the AgentAccountSearch class, and read access to Account and the returned fields. The task does not ask for a permission set, so a person grants this after deploy; missing object or field access makes the action fail with an error.
- Contains-match cannot use the Name index, so very large orgs may be slow. Very broad texts in a bulk call can reach the 10000-row cap; affected responses say the search was too broad.
- Whether the test can read the class Body during a check-only deployment was not verified in the org; if it cannot, criteria 7 and 9 need another proof.

## Check-only validation in `agentforce-dev`

Job `0Afaj00000wIz22CAC` · Succeeded · 13 test(s) run · nothing was deployed.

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
Opened by the `/develop` pipeline. Guardrails: only `agentforce-dev` was touched, check-only; no data changed; agents wrote only the files above. Evidence: `tasks/REQ-agent-account-search.json`, `.plan.json`, `.review.json`, `.validation.json`.

🤖 Generated with [Claude Code](https://claude.com/claude-code)
