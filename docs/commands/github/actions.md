# actions

Workflow runs from pull requests of forks or bots can stop in the status
`action_required` until a maintainer approves them. `pkgmgr actions` finds
and approves them through the `gh` CLI with your own `gh` login.

## pending

```bash
pkgmgr actions pending
pkgmgr actions pending --owner alice --json
pkgmgr actions pending --repos alice/mytool
```

`pending` lists every run in `action_required` across the given
repositories (`--repos OWNER/REPO ...`), or across all non-archived
repositories of the given owners (`--owner OWNER ...`) that your `gh` login
can see. Without either it uses the owners of the `github.com` repositories
in the pkgmgr config.

Each run shows repository, run id, workflow, event, branch, pull requests,
actor, creation time, URL and the approve command. Names come from the
fork, so characters that could act on the terminal show as escapes.
`--json` prints the runs as JSON. `pending` changes nothing.

It exits 1 when

- an API call failed, for example because an organization does not let your
  login list its repositories; the runs of the other repositories are still
  listed
- an `--owner` or `--repos` value has the wrong form
- the config holds no `github.com` repository to take owners from
- `gh` is missing

## approve

```bash
pkgmgr actions approve alice/mytool 1234567890
pkgmgr actions approve alice/mytool 1234567890 --yes
```

`approve` fetches the run and refuses unless it is in `action_required`.
It shows what gets approved and asks `y/N` on a terminal. A no approves
nothing and exits 1. Without a terminal it needs `--yes`.

It then calls `POST /repos/{owner}/{repo}/actions/runs/{run_id}/approve`.
A 403, 404 or 422 prints the message of GitHub and exits 1.

An approved run starts and can use the secrets its workflow may use. An
approval cannot be taken back.

## Rules

`OWNER/REPO` and `RUN_ID` (digits only) are checked before any API call.

Approving needs write access to the repository: the `repo` scope or
`actions:write`.

A run in `waiting` waits on an environment protection rule instead.
Review that deployment on the page of the run.
