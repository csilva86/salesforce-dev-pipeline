# Client mode: the pipeline as an engine of salesforce-delivery

[salesforce-delivery](https://github.com/csilva86/salesforce-delivery) takes a client's
functional requirements to a closed gap. Org Assessment finds the gaps; this pipeline builds the
ones the consultant chooses. For a real client, the pipeline does not run in this public
repository: tasks, plans, reviews, validations, source and pull requests are the client's.

## The client's construction repository (G9)

In this repository, at a release tag and with no local changes:

```powershell
git checkout v1.0.0
python scripts/client_repo.py init "C:\Users\<you>\Clientes\acme\construcao" --alias acme-uat
```

It copies the pipeline (agents, hooks, scripts, contracts, tests, CI) without the demo work
(`tasks/`, `runs/` and the source under `force-app/main/default/`), and writes a
`pipeline.config.json` with the client's org as `devOrgAlias`, no extra orgs, and the engine's
tag and commit. Then, in the new folder:

```powershell
git init -b main
git add -A
git commit -m "Construction repository from the pipeline v1.0.0"
gh repo create <owner>/acme-construcao --private --source . --push
python scripts/check_org.py
```

From then on, `/develop` runs in that repository, with its own hooks, exactly as here. Only a
person runs `client_repo.py` (the hook blocks it for agents): it decides which org the agents may
touch.

## Never production (G8)

`python scripts/check_org.py --alias <ORG>` reads the Organization record once and writes
`runs/org-gate/<ORG>.json`. It allows a sandbox, a Developer Edition, or a trial or scratch org,
and refuses everything else as production. `validate_run.py` refuses to validate in an org
without an allowed gate from the last 7 days.

## Gaps from the client folder

`/develop <client>/avaliacao/reports/<alias>/<timestamp>/gaps.json` reads the gaps Org
Assessment wrote into the client folder. `contracts/gaps.schema.json` is the product's v1
contract, and `tests/test_contracts.py` checks that the pipeline turns real Org Assessment output
into valid tasks. The client folder's `entrada/`, `privado/` and `entrega/` are sealed
(`.claude/hooks/guard_client.py`).

## Upgrading the engine

A newer tag of the pipeline is merged into the client repository through a pull request, like
any change; `pipeline.config.json` keeps the client's org.
