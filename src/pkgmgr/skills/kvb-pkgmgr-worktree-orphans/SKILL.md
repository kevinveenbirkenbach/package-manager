---
name: kvb-pkgmgr-worktree-orphans
description: >
  Find abandoned branches and worktrees.
---

`pkgmgr worktree orphans` finds merged branches and worktrees and those with
open changes nobody works on any more, and proposes a step for each; it only
reads, apart from its fetch. This skill lists and proposes; it removes
nothing.

## When

On "verwaiste branches", "alte worktrees", "was kann weg", and with
`--sizes` when disk runs short.

## Step 1: find

Per repository in scope, from inside it (`--all`: every managed one):

1. No fetch of your own: pkgmgr fetches without auto-maintenance (the
   `kvb-pkgmgr-branch-cleanup` reason).
2. `pkgmgr worktree orphans --stale-days 7 --top 5 --merged-into <line>`, one
   `--merged-into` per integration line, another limit only when asked for.
   `--sizes` orders by worktree size (slow, `du`), only when disk matters.
   `--json` lists every row, active ones included.

Without forge facts (a `forge unavailable` warning) a squash of several
commits, a rebase that changed a patch or a merge commit on the branch stays
unmerged. Say so above the summaries.

| Class | Means | Proposal |
| --- | --- | --- |
| `merged-clean` | merged, nothing dirty | `kvb-pkgmgr-gc` |
| `merged-dirty` | merged, dirty files | `archive`, `keep` or `delete` |
| `stale-open` | unmerged, dirty or unpushed (no remote counts), idle beyond the limit, not busy | `archive`, `keep` or `delete` |
| `stale` | worktree metadata whose checkout is missing | `pkgmgr gc --risk medium` |
| `active` | anything else; always the main worktree, protected lines and `archive/` branches | `keep` |

Never propose a step for a `keep (<why>)` row: gc would keep it for that reason.
`host_pid_namespace: false` leaves busy and locks unknown: say so. Never
`git worktree prune` a `stale` row: a sandbox hides live worktrees' gitdir
stubs; `pkgmgr gc --risk` plans them as `registration` items instead.

## Step 2: propose

Print each repository's summary, then per row:

- **merged-clean**: hand the rows to the `kvb-pkgmgr-gc` skill; its dry run
  decides. A row its dry run does not list stays.
- **merged-dirty**, **stale-open**: rerun with `--json` into
  `/tmp/orphans-<repo>-<N>.json` and propose, per row and naming what a
  delete loses (dirty files, unpushed commits):
  - `archive` (loses nothing): commit the changes, then
    `git branch -m <branch> archive/<branch>` and `git worktree remove
    <path>` once clean.
  - `keep`: nothing changes.
  - `delete`: `pkgmgr branch purge --branch <name>`, which asks y/N and
    deletes remote branches too.

`git branch -D`, `git worktree remove` (EBUSY in a sandbox) and
`pkgmgr branch purge` run on the host, never inside a sandbox.

## Step 3: report

Per repository: rows handed to gc and the proposal for every other row, each
with its reason.

## Rules

- A selection from an earlier run does not carry over.
- Never route around a refusal through another command.
