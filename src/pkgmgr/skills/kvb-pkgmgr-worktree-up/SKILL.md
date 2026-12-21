---
name: kvb-pkgmgr-worktree-up
description: >
  Check a branch out into a worktree.
---

`pkgmgr worktree up` creates the worktree: it fetches origin without
auto-maintenance, checks out an existing branch, tracks `origin/<branch>` or
creates the branch with `--no-track` from `--base` (origin's default branch
when omitted), assigns a slot and runs the pinned `worktree-init` hook.

## Step 1: place

Always pass `--path`, inside a directory the session may write to (Claude
Code: a `sandbox.filesystem.allowWrite` root), else
`<repo>/.worktrees/<branch>` where the repository ignores `.worktrees/`.
pkgmgr's standard path under `directories.worktrees` only where that root is
writable too: a sandbox cannot write anywhere else.

## Step 2: create

From inside the repository:

```bash
pkgmgr worktree up <branch> --path <dir> --json
```

`--base <ref>` only for a new branch that must not start at origin's default
branch. Read `path`, `origin`, `slot`, `hook` and `warnings`:

- **Exit 2** refused (path exists, invalid name, a filter or network setting
  in the repository config): report the line; never `git worktree add`
  around it.
- **Exit 1**: the `worktree-init` hook failed and the worktree stays; report
  the hook output and do not retry blindly.
- **`hook` `not pinned: worktree-init in <Makefile>`**: pkgmgr ran no init,
  because only the pkgmgr config pins a hook (`worktree_hooks`, keyed
  `<provider>/<account>/<repository>`); a Makefile target is reported, never
  run. Say so; the project's rules decide whether the target runs by hand.
- **`warnings`** (`fetch failed`, `fetch skipped`): the base may be stale; say
  so.

The worktree goes later through the `kvb-pkgmgr-worktree-cleanup` skill,
never by hand.
