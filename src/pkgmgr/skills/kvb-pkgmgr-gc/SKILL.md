---
name: kvb-pkgmgr-gc
description: >
  Remove merged branches and worktrees, and plan every other repository
  cleanup by risk. Trigger on "branches aufräumen", "worktrees aufräumen".
---

`pkgmgr gc` runs the worktree cleanup and the branch cleanup in one pass: a
merged worktree goes together with its local and remote branches, a pushed
but unmerged clean worktree goes while its branch stays, and a merged branch
without a worktree goes. `pkgmgr gc --risk` plans every other cleanup too,
each item with a risk class.

## Branches and worktrees

Run the steps of the `kvb-pkgmgr-branch-cleanup` skill
(`${CLAUDE_SKILL_DIR}/../kvb-pkgmgr-branch-cleanup/SKILL.md`) with these
changes:

- **Dry run**: `pkgmgr gc --json --sizes --min-age 24 --merged-into <line>`,
  `--all` only when every managed repository is in scope, output to
  `/tmp/gc-<N>.json`.
- **Worktree items**: the hook, sandbox and EBUSY rules of the
  `kvb-pkgmgr-worktree-cleanup` skill hold for every item with a worktree.
- **Apply**: `pkgmgr gc --apply --json --branch <name or path>`, one
  `--branch` per chosen item, `| tee /tmp/gc-apply-<N>.json`, on the host.

## Risk plan

`pkgmgr gc --risk high --json | tee /tmp/gc-risk-<N>.json` lists every item
with `kind`, `name`, `risk` and `reason`, read without changing anything:

| Kind | Source | Risk |
| --- | --- | --- |
| `worktree`, `branch`, `stale` | merged or pushed git items | low to high |
| `image`, `build-cache`, `container`, `volume` | docker | low to high |
| `tmp` | children of `/tmp` | low with `--owners`, else higher; high with a git checkout anywhere inside |
| `compose-container`, `compose-network`, `compose-image` | compose project whose `working_dir` is gone | medium |
| `compose-volume` | the same project's volumes | high |
| `objects` | a repository's object store, size only | high and never pruned: a `--shared` clone outside the scanned roots may borrow the objects, and `git repack --unpack-unreachable` dates an object by its pack, not by how long it is unreachable |
| `clone` | standalone clone under `.state/` or `.worktrees/`, size only | high and never removed: a `--shared` clone outside the scanned roots may borrow its objects |
| `nix-garbage`, `nix-generation` | dead store paths, generations older than 14 days, never the current one | medium |
| `nix-optimise` | `nix store optimise` | low |
| `ignored` | `git clean -X` output that a `.gitignore` pattern of the worktree ignores, never one matched only by `.git/info/exclude` or a global excludes file, a path with a known secret file name (`.env*`, `*.key`, `*.pem`, `.pgpass`, `.docker/`, vault files and more), tool state or data (`.state/`, `.claude/`, `*.sqlite` and more), a git checkout or git directory, or a mount point | medium |
| `registration` | worktree registration whose checkout is gone | low only when its HEAD is on another ref, high when no other ref reaches it |
| `remote-ref` | remote-tracking ref gone upstream | low when another ref holds its commits, else medium |

Apply, each item re-checked by its source right before its delete:

- `pkgmgr gc --risk low --apply --json` removes exactly the low items.
- `pkgmgr gc --risk high --json --pick <kind>:<name>`, repeatable, removes
  exactly the chosen low or medium items. A pick of a high item is refused,
  and a key not in the plan stops the run, both before anything is removed.
  `worktree`, `branch`, `stale`, docker and `tmp` items delete only as low:
  a pick of a medium one ends `skipped`.
- Both refuse outside the host PID namespace (exit 2).

Read every item's `result`: `done`, `skipped: <why>` (changed since the
plan), `refused: <why>` or `failed: <why>`. Never remove by hand what pkgmgr
skipped or refused, and never forge a plan entry to get past a refusal.
