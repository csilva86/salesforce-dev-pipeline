# Check-only validation and the pull request (M4)

```
check_scope.py --reviewed ──► validate_run.py ──► pr_body.py ──► "Posso abrir o PR?" ──► commit · push · gh pr create
       (gate)                (pipeline-dev,          (evidence)         (the human)          (pipeline/<id> only)
                              nothing deployed)
```

## `scripts/validate_run.py <TASK_ID>`

1. Refuses unless `check_scope.py <TASK_ID> --reviewed` passes: the run is in
   scope and the reviewer approved.
2. Runs, with only the plan's files and test classes:

   ```bash
   sf project deploy validate --source-dir <each plan file> \
     --test-level RunSpecifiedTests --tests <each test class> \
     --target-org pipeline-dev --wait 30 --json
   ```

   (`RunLocalTests` when the plan has no Apex test class.) The command is
   checked by the guard hook's own function before it runs, so the script can
   do nothing the hook would block.
3. A failed `deploy validate --json` reports only the job id, so the details
   come from `sf project deploy report --job-id <id>`.
4. Writes `tasks/<TASK_ID>.validation.json` and passes only when:
   - the validation succeeded and the org confirms it was check-only;
   - no component failed and no test failed;
   - every test the plan maps to a criterion passed (a test that did not run
     fails);
   - every Apex class and trigger of the plan reached `minCoveragePerClass`
     (85 %) — a class missing from the coverage report counts as 0 %.

If the org ever reports a deploy that is not check-only, the script stops and
says so: that would mean something is badly wrong.

`--from-json <file>` re-reads a saved `sf ... --json` output without calling
the CLI (useful to inspect a run).

## `scripts/pr_body.py <TASK_ID>`

Refuses unless the review gate and the validation passed. Writes
`tasks/<TASK_ID>.pr.md` and prints the title
(`[pipeline] <TASK_ID>: <task title>`). The body has: the business rule and
its source; each acceptance criterion with the test that proves it and its
result; the files with their agents; the review; the validation job and
coverage; and the human's steps after the merge (deploy with the same tests,
then re-run the Org Assessment to close the loop).

## Publishing

Only after the human answers yes to *"Posso fazer o commit, enviar a branch e
abrir o PR?"*, the orchestrator runs `git add`, `git commit`,
`git push -u origin pipeline/<TASK_ID>` and
`gh pr create --base main --head pipeline/<TASK_ID>`. The hook allows git
writes only on `pipeline/*` branches and blocks pushes to `main`, force
pushes, deletes, history rewrites, `git config`, and every `gh` command except
creating and reading pull requests. Merging stays with the human; CI runs on
the PR.

The PR commits the evidence with the code: `tasks/<id>.json`, `.plan.json`,
`.review.json`, `.validation.json` and `.pr.md`.
