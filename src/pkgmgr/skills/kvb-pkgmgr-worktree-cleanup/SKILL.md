---
name: kvb-pkgmgr-worktree-cleanup
description: >
  Remove merged or pushed clean worktrees.
---

`pkgmgr worktree cleanup` removes a clean worktree whose commits are merged
or pushed: the pinned `worktree-fini` hook, its compose stack with volumes and
images, the checkout; the branch stays. Run the steps of the
`kvb-pkgmgr-branch-cleanup` skill
(`${CLAUDE_SKILL_DIR}/../kvb-pkgmgr-branch-cleanup/SKILL.md`) with these
changes.

## Changes

- **Dry run**: `pkgmgr worktree cleanup --json --sizes --min-age 24
  --merged-into <line>`, output to `/tmp/worktree-cleanup-<N>.json`. A
  candidate may be `unmerged` with `unpushed` 0: its worktree goes, its
  branch stays; its row says so.
- **Hooks**: `hook:worktree-fini` among the `actions` means the pkgmgr config
  pins it (`worktree_hooks`, keyed `<provider>/<account>/<repository>`).
  Without it pkgmgr runs no fini hook, even where the worktree's Makefile
  defines a `worktree-fini` target: name such a target in the item's note,
  since its teardown then does not run. Never run the target in place of
  pkgmgr.
- **Apply**: `pkgmgr worktree cleanup --apply --json --branch <name or path>`,
  one `--branch` per chosen item, `| tee
  /tmp/worktree-cleanup-apply-<N>.json`, on the host: pkgmgr refuses inside a
  sandbox, and `git worktree remove` fails with EBUSY on a read-only
  `.git/worktrees/<id>` mount. Never remove a checkout or its metadata by
  hand.
- **Dirty or unpushed worktrees** reach the unmerged step; the
  `kvb-pkgmgr-worktree-orphans` skill finds the abandoned ones among them.
