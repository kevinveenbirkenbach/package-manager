---
name: kvb-pkgmgr-worktree-cleanup
description: >
  Remove merged or pushed clean worktrees.
---

`pkgmgr worktree cleanup` removes a clean worktree whose commits are merged
or pushed: the pinned `worktree-fini` hook, its stopped compose stack with the
images, the checkout. The branch stays, and so do the stack's volumes unless
the branch is merged. Run the steps of the `kvb-pkgmgr-branch-cleanup` skill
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
- **Kept worktrees**: `skip` names a stack that is not stopped, a rebase or
  merge that stopped half way, a mount, or an ignored secret or checkout
  (`ignored <path> ...`). Report it with its path; never stop the stack, end
  the rebase or delete the file to get the worktree removed. A path the
  project generates, such as `.env`, is the operator's to pin as
  `worktree-disposable` in the same `worktree_hooks` entry.
- **Apply**: `pkgmgr worktree cleanup --apply --json --branch <name or path>`,
  one `--branch` per chosen item, `| tee
  /tmp/worktree-cleanup-apply-<N>.json`, on the host: pkgmgr refuses inside a
  sandbox, and `git worktree remove` fails with EBUSY on a read-only
  `.git/worktrees/<id>` mount. Never remove a checkout or its metadata by
  hand.
- **Dirty or unpushed worktrees** reach the unmerged step; the
  `kvb-pkgmgr-worktree-orphans` skill finds the abandoned ones among them.
