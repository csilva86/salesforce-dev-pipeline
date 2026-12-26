# Tasks: the contract between the inputs and the agents

Every piece of work enters the pipeline as one file, `tasks/<id>.json`,
validated by [`contracts/task.schema.json`](../contracts/task.schema.json).
Agents (from M2) read tasks; they never read `gaps.json` or a requirement
directly, and they only start on tasks whose `status` is `ready`.

## Two ways in

### From an Org Assessment gap

```bash
python scripts/gaps_to_tasks.py from-gaps ../OrgAssessment/reports/<org>/<date>/gaps.json
python scripts/gaps_to_tasks.py from-gaps <gaps.json> --only BR-07.2 BR-04.1   # some gaps only
python scripts/gaps_to_tasks.py from-gaps <gaps.json> --dry-run                # show, write nothing
```

One task per gap (`not_met` or `partial`), id `GAP-<check_id>`. The script
prints a summary and warns about checks that were `not_assessed`. It never
overwrites an existing task file unless you pass `--force`.

### From a written requirement

The `/develop` orchestrator (M2) turns your text into a requirement file with
verifiable acceptance criteria:

```json
{
  "id": "loss-reason-required",
  "text": "Quando uma oportunidade for perdida, o vendedor tem que informar o motivo.",
  "title": "Loss reason required on Closed Lost opportunities",
  "business_rule": "Every lost opportunity records why it was lost.",
  "area": "objects-config",
  "severity": "high",
  "kind": "metadata",
  "acceptance": ["An Opportunity with StageName = Closed Lost and no Loss_Reason__c cannot be saved."]
}
```

```bash
python scripts/gaps_to_tasks.py from-requirement requirement.json
```

An optional `"target_org": "agentforce-dev"` makes the run retrieve from and
validate in that org instead of `pipeline-dev`. It must be listed in
`extraOrgAliases`, and it is part of the fingerprint: changing it after
`confirm` needs `reopen` and `confirm` again.

The task (`REQ-<id>`) always starts as `needs-confirmation`.

## Triage

`kind` comes from the failed rule's type first, then from the area:

| Rule type | Kind | Status | Why |
|---|---|---|---|
| `picklist_values` | metadata | ready | field metadata |
| `object_access` | metadata | ready | permission set metadata |
| `system_permissions_absent` | metadata | ready | permission set metadata |
| `objects_exist` (custom objects only) | metadata | ready | custom object metadata |
| `objects_exist` (standard objects only) | admin-action | not-for-pipeline | comes from a feature or license |
| `objects_exist` (mixed) | metadata | needs-confirmation | a person splits the work |
| `no_legacy_automation` | code | needs-confirmation | rebuilt as an Apex trigger handler (new Flows are out of scope); confirm the target |
| `licenses_available` | admin-action | not-for-pipeline | buy or free licenses |
| `limit_usage_below` | admin-action | not-for-pipeline | reduce usage or raise the limit |
| unknown type, known area | by area | needs-confirmation | `objects-config`/`permissions` → metadata, `automations` → code, `licenses-users`/`limits` → admin-action |
| unknown type and area | out-of-scope | not-for-pipeline | |

Two checks look at the whole gaps file, not just one gap. A `code` or
`metadata` task drops to `needs-confirmation` when:

- **it depends on a missing object:** another gap in the same file says the
  object it touches does not exist (for example, access to `Quote` while
  `Quote` itself is missing). It cannot be deployed until that gap is closed.
- **it points at a profile:** a name with a space ("Standard User") is a
  profile, not a permission set. The pipeline does not edit profiles.

## Agreeing to a task: fingerprint, reopen, exceptions

When a task becomes `ready` (a gap task at creation, a requirement when you
`confirm` it), `triage.content_sha256` records a fingerprint of what was
agreed: title, business rule, area, severity, kind, acceptance criteria and
exceptions. `check_scope.py` refuses a run whose task no longer matches it, so
nobody — agent or person — can change a criterion silently.

To change a ready task:

```bash
python scripts/gaps_to_tasks.py reopen <TASK_ID>     # back to needs-confirmation
# edit tasks/<TASK_ID>.json
python scripts/gaps_to_tasks.py validate
python scripts/gaps_to_tasks.py confirm <TASK_ID>
```

`reopen` and `confirm` are human-only: the guard hook blocks agents from both.

**Exceptions.** Rarely a class must break a review rule on purpose — for
example, write audit records in system mode. A person adds it to the task:

```json
"exceptions": [
  {"rule": "APX-USER-MODE", "scope": "AuditLogWriter",
   "reason": "Audit rows must be written even for users who cannot read them."}
]
```

Only `APX-USER-MODE` and `APX-SHARING` can be excepted, for one named class or
trigger. `review_rules.py` reports matching findings as `accepted` instead of
`blocker`; the reviewer checks the exception is used only there and only for
that reason; the PR lists it. Loops, hardcoded ids, injection and tests
without asserts are never excepted.

## Statuses

| Status | Meaning | Who moves it on |
|---|---|---|
| `ready` | agents may start | — |
| `needs-confirmation` | a person checks the task (kind, acceptance) first | **you**: `python scripts/gaps_to_tasks.py confirm <id>` |
| `not-for-pipeline` | admin action or out of scope; listed in the run report only | — |

`confirm` is human-only (guardrail G5): the guard hook blocks agents from
running it, and the schema rejects a `ready` requirement without
`triage.confirmed_at`. Run it in your own terminal, not through Claude Code.
To correct a task before confirming, edit its JSON and run
`python scripts/gaps_to_tasks.py validate`.

## Acceptance criteria

Built from the rule (for example "Permission set Sales_Rep grants Read and
Edit on Account."), falling back to the gap's `what`. The last criterion is
always the closed loop: *"Org Assessment check `<check_id>` reports met when
the assessment is run again."*

## Client data (G7)

A task keeps the check id, the rule, the acceptance criteria and a trimmed
copy of the evidence (at most 20 items, lists cut at 25 entries, Salesforce
record ids replaced by `<record-id>`). It does not
keep the path of the gaps file or of the snapshot, because they name the
client's org; `origin.gaps_sha256` links the task back to the exact file.
`gaps.json` itself never enters this repository.

## Checking tasks

```bash
python scripts/gaps_to_tasks.py validate              # every tasks/*.json
python scripts/gaps_to_tasks.py validate tasks/GAP-BR-07.2.json
```

CI runs the same check on whatever is committed under `tasks/`.
