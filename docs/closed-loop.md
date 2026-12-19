# The closed loop (M5)

A gap is closed when the org says so, not when the code merges:

```
Org Assessment ──► gaps.json ──► /develop ──► PR ──► merge ──► deploy ──► Org Assessment ──► close_loop.py
   (not_met)                      (pipeline)        (person)   (person)      (same rules)      tasks/<id>.closed.json
```

## Steps

1. **Assess.** In the Org Assessment repository, run `/run-assessment` with an
   approved requirements file on the dev org. Gaps go to
   `reports/<alias>/<timestamp>/gaps.json`.
2. **Build.** In this repository:
   `/develop <path to that gaps.json>`, pick a `ready` gap, and follow the run
   to the pull request.
3. **Merge and deploy** (a person). The PR's last section has the deploy
   command, with the same tests.
4. **Re-assess.** Run `/run-assessment` again with the **same** requirements
   file on the same org.
5. **Record.**

   ```bash
   python scripts/close_loop.py GAP-<check id> ../OrgAssessment/reports/<alias>/<new timestamp>/results.json
   ```

   - exit 0, `closed`: the check is `met`. Commit `tasks/<id>.closed.json`
     through a small PR.
   - exit 1, `open`: still `not_met` or `partial` — look at the summary; the
     deploy may not have happened, or the fix did not meet the rule.
   - exit 2, `inconclusive`: other project, results not newer than the gap,
     check missing or in error.

`close_loop.py` refuses written requirements (there is no assessment check)
and runs that never passed validation. The record keeps the results file's
SHA-256, never its path (G7).
