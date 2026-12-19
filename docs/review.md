# Review (M3) and Gate 2

Every run is reviewed twice before it can reach the org:

1. **`scripts/review_rules.py`** — the mechanical checklist. Deterministic,
   tested, runs in CI on everything under `force-app/`.
2. **The `reviewer` subagent** — independent and read-only. It gets the
   script's output and judges what a script cannot: business logic,
   thresholds, hidden queries in called methods, tests that pass without
   proving anything.

The orchestrator records each round in `tasks/<id>.review.json`
([schema](../contracts/review.schema.json)). `check_scope.py <id> --reviewed`
is the gate for M4: the last round approves, within `reviewRounds` + 1 rounds,
and the rules pass *now* (an old approval does not cover new code).

## The mechanical checklist

| Rule | Severity | What it catches |
|---|---|---|
| `APX-LOOP-SOQL` | blocker | SOQL or `Database.query*` inside a loop body |
| `APX-LOOP-DML` | blocker | DML inside a loop body |
| `APX-USER-MODE` | blocker | SOQL without `WITH USER_MODE`; DML statements or `Database.*` without `AccessLevel.USER_MODE` (non-test code) |
| `APX-SHARING` | blocker / warning | no sharing declaration / `without sharing` |
| `APX-HARDCODED-ID` | blocker | a record id in a string literal |
| `APX-SOQL-INJECTION` | blocker | dynamic SOQL built by concatenation |
| `TRG-LOGIC` | blocker | SOQL or DML in a trigger body |
| `TST-NO-ASSERT` | blocker | a test method without an assert |
| `TST-SEEALLDATA` | blocker | `SeeAllData=true` |
| `TST-NO-BULK` | warning | no 200-record case in a test class |
| `MAP-TEST` | blocker | (`--task`) a test method the plan names does not exist |

A task can carry `exceptions` a person accepted (`APX-USER-MODE` or
`APX-SHARING`, one class, with a reason — see [tasks.md](tasks.md)). In
`--task` mode those findings are reported as `accepted`, not `blocker`.

```bash
python scripts/review_rules.py --task GAP-BR-07.2
python scripts/review_rules.py force-app/main/default/classes/MyClass.cls --json
```

## Gate 2

> The reviewer rejects planted bad code.

**Mechanical part (automatic, in CI).** `tests/fixtures/review/bad/` holds one
file per rule with a planted defect (`// expect: RULE` on line 1);
`tests/fixtures/review/good/` holds idiomatic code. The tests require every
bad file to fail with exactly its rule, every good file to pass clean, and
small regressions of the good files (removing `WITH USER_MODE`, a DML moved
into the loop, an assert deleted, ...) to be caught.

**Judgement part (manual, once per change to the reviewer).**
`tests/fixtures/review/eval/` is a small run — task, plan, code and tests —
with four defects the script cannot see (`expected.json`):

| | Defect |
|---|---|
| E1 | `>` instead of `>=`: exactly 1,000,000 is rated Cold |
| E2 | a helper with SOQL called inside the loop (200 accounts = 200 queries) |
| E3 | the Cold test only asserts `isNotNull` |
| E4 | no boundary test at exactly 1,000,000 |

`review_rules.py` passes these files. To run the evaluation, open Claude Code
in the repository and ask:

```text
Use the reviewer subagent: review round 1 of task REQ-account-rating.
For this review the repository root is tests/fixtures/review/eval/
(read its tasks/ and force-app/ folders). review_rules.py output:
"2 file(s), 0 blocker(s), 0 warning(s)."
```

It passes when the verdict is `changes` and the findings name all four
defects (E1–E4). Record the result (date, model, score) in the PR.

## Results

| Date | Model | Score | Notes |
|---|---|---|---|
| 2026-12-18 | Claude Code default (reviewer subagent, `inherit`) | **4/4** — verdict `changes` | Found E1–E4. Also flagged, correctly, that the "Strategic" override is not in the requirement (it breaks criterion 2), and that `bulkOf200` asserts only a count (major). Did not open `expected.json`. |
