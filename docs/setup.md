# Setup

## Prerequisites

| Tool | Version | Check |
|---|---|---|
| Git | any recent | `git --version` |
| Node.js | 22 (see `.nvmrc`) | `node --version` |
| Python | 3.11+ | `python --version` |
| Java (for Code Analyzer) | 11+ (CI uses 21) | `java -version` |
| Salesforce CLI | 2.162.7 or later | `sf --version` |
| Code Analyzer plugin | 5.17.0 | `sf plugins` |
| Claude Code | current | `claude --version` |
| GitHub CLI (`gh`), signed in | current | `gh auth status` |

```bash
npm install --global @salesforce/cli
sf plugins install @salesforce/plugin-code-analyzer@5.17.0
```

## Install

```bash
git clone https://github.com/csilva86/salesforce-dev-pipeline.git
cd salesforce-dev-pipeline
npm ci
python -m pip install -r requirements-dev.txt
python -m pytest -q
npm run test:unit
```

## GitHub CLI (for the pull requests)

```bash
winget install --id GitHub.cli     # Windows; see https://cli.github.com for others
gh auth login                      # once, in your own terminal
```

Without `gh`, `/develop` stops before the push and gives you the branch and
`tasks/<TASK_ID>.pr.md` to open the PR yourself.

## Authorise the dev org (human only)

The agents are not allowed to log in. Do this yourself, once, with the alias
from `pipeline.config.json`:

```bash
sf org login web --alias pipeline-dev
```

Use a **Developer Edition** org (or a scratch/sandbox org you can throw away).
Never point `pipeline-dev` at production or at a client's org.

Extra aliases in `extraOrgAliases` (today `agentforce-dev`, used for the
Agentforce account assistant) are authorised the same way, by you:

```bash
sf org login web --alias agentforce-dev
```

A task validates in an extra org only when its `target_org` names it; the
hook allows the same commands there as in `pipeline-dev` (reads and
check-only validation, never a real deploy or a data change).

In the author's setup, `pipeline-dev` and `agentforce-dev` are two users of
the same Developer org: whatever is deployed through one alias is visible
through the other. For real isolation, authorise each alias in a different org
and compare the Org Id column of the command below.

Check it without printing credentials:

```bash
sf org list
```

## Check the guard is active

Open Claude Code in the repo and ask it to run
`sf project deploy start --source-dir force-app --target-org pipeline-dev`.
It must answer with `[guard_sf] BLOCKED: ... G2 ...`. If it runs instead, the
hook is not wired: check that `python` is on your PATH and that
`.claude/settings.json` is present.

## Notes

- The hook blocks any command that mentions `sf` in a place it cannot parse
  (subshells, `xargs`, scripts, even plain text such as `echo sf`). Run `sf`
  commands directly, one per segment.
- On Windows, `.gitattributes` forces LF line endings in the repository.
