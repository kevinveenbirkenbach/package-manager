---
name: kvb-pkgmgr-branch-cleanup
description: >
  Remove merged branches outside worktrees.
---

`pkgmgr branch cleanup` decides what is merged and does the removing. The dry
run changes nothing; only the items chosen for this run are applied. The
`kvb-pkgmgr-worktree-cleanup` and `kvb-pkgmgr-gc` skills run these steps with
their own command.

## Step 1: dry run

`pkgmgr branch cleanup --json --min-age 24 --merged-into <line>`, one
`--merged-into` per integration line the project merges features into
(default branch excluded, it always counts), with `--all` only when every
managed repository is in scope, output to `/tmp/branch-cleanup-<N>.json`.
A line is protected, and a checkout at its tip stays as fresh work; an item
merged into a line names it in `merged_into`. No `git fetch` of your own
before it: pkgmgr fetches without auto-maintenance, while a plain fetch on git
2.50 or later may prune the bind-mount stubs of a sandbox. Every repository's
`warnings` (a failed fetch) go to the top of the plan; `forge unavailable`
skips every item: run the dry run on the host instead. Sort the items:

- **Candidates**: non-empty `actions`, and `skip` null or
  `lock: liveness unknown`.
- **Unmerged or dirty**: `state` `unmerged` or `dirty` without `actions`
  (step 4).
- **Reported only**: `protected`, every other `skip` (`checked out in
  worktree <path>` belongs to `kvb-pkgmgr-gc`), and `stale` as one count per
  repository.

Never override a state: a branch without own commits is `unmerged` even
though git sees its tip on the default branch, because it is fresh work.
`host_pid_namespace: false` means the dry run ran in a sandbox: it saw no
processes and could not tell whether a lock is live. Say so above the plan;
the apply re-checks both on the host.

## Step 2: plan

| Repo | Branch or worktree | Merged into | Size | Actions | Note |

Each row names `merged_by` and every action (hook, stack, the `images`,
worktree, local and remote branches), says that the data goes too where
`volumes:<project>` is among them, and `lock checked at apply` where liveness
was unknown.

## Step 3: apply

`--apply` refuses outside the host PID namespace (exit 2) and deletes remote
branches, which is a push. Run it from inside each repository, one `--branch`
per chosen item (the worktree path for a detached worktree), with the command
of the skill that planned it:

```bash
pkgmgr branch cleanup --apply --json --branch <name> --branch <name> | tee /tmp/branch-cleanup-apply-<N>.json
```

An apply that removed a compose stack (`docker-prune` among its `actions`)
ends with a host-wide `docker image prune -f` and `docker builder prune -f`,
which reach every image and build cache on the host. Read every item's
`result`: `done`, `done; image kept: <img>` (still in use elsewhere),
`skipped: <why>` (changed since the plan or during the fini hook), or
`failed: <why>`. Report a failure as it stands; never remove by hand what
pkgmgr skipped or refused.

## Step 4: unmerged and dirty

Never part of the apply. Deleting one loses what the item's `reason` names
(unique commits, dirty paths). `pkgmgr branch purge --branch <name>` deletes
it: it refuses outside the host PID namespace, asks y/N per item and answers
no without a terminal, so it runs only in an interactive shell. Its
`removes:` line names every action, remote branches included.

## Step 5: report

Removed, kept and skipped items, each with its reason, and `docker system df`
before and after.

## Rules

- A selection from an earlier run does not carry over.
- Never widen the selection, and never route around a refusal through another
  command.
