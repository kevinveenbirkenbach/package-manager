# gc

`pkgmgr gc` cleans up worktrees and branches in one pass, and reports what
uses the disk.

```bash
pkgmgr gc
pkgmgr gc --apply
pkgmgr gc --all --json
pkgmgr gc --report --docker
```

Without `--report`, `gc` runs both cleanups in one pass:
[worktree cleanup](worktree.md#cleanup) and
[branch cleanup](branch.md#cleanup). It does so for the current
repository, or with `--all` for every managed one.

It is a dry run until `--apply`, and `--json` prints the plan for other
tools. It takes `--branch`, `--exclude`, `--merged-into`, `--sizes` and
`--min-age` as the two cleanups do, and has the same exit codes.

`gc` keeps the same work as they do. See
[what a cleanup keeps](worktree.md#what-a-cleanup-keeps) and when
[the volumes of a stack](worktree.md#volumes-of-a-compose-stack) go.

## Host-wide docker cleanup

When `gc --apply`, `worktree cleanup --apply` or `branch purge` removed a
worktree with its compose stack, pkgmgr also runs `docker image prune -f` and
`docker builder prune -f`. Both act on the whole host, not only on the
repository: they remove dangling images and unused build cache. The plan lists
this step as `docker-prune`.

They are skipped when a repository was refused. `branch cleanup` alone touches
no stack and never runs them.

## gc --report

`--report` prints a disk inventory and changes nothing:

- the size of each worktree
- every worktree with uncommitted changes or one that cannot be read,
  with a flag that says whether its content already exists in a ref
- the children of each `--root` directory
- core dumps
- docker usage, with `--docker`
- the indexes of codebase-memory-mcp
- free space per filesystem

| Option | Meaning |
| --- | --- |
| `--root DIR` | also measure the direct children of DIR; repeatable |
| `--threshold-mb MB` | list only `--root` children larger than MB; 0 lists all |
| `--docker` | also read `docker system df` |
| `--json` | print the inventory as JSON |

## gc --risk

`--risk low|medium|high` plans more kinds of items and gives each a risk
class: branches, worktrees, docker volumes, unused images, idle build
cache, stopped containers, `/tmp` entries, graphs of codebase-memory-mcp
whose root is missing, orphaned compose projects, git object stores,
`.state` clones, nix garbage and generations, ignored build output,
prunable worktree registrations and stale remote refs. It prints the
items up to the given class.

`--apply` acts on exactly the low items of that plan and needs `--risk low`.
Look at the plan first. These items are low:

- a clean worktree whose commits are merged and on a remote
- a dangling image, a stopped container without volumes and build cache that
  nothing used for more than 7 days
- a `/tmp` entry whose task is done, see `--owners` below
- an index of codebase-memory-mcp whose directory is gone or no git repository
- the registration of a worktree that is missing for longer than
  `gc.worktreePruneExpire` of git, and a remote-tracking ref that is gone on
  the remote, when another ref still holds the commits
- `nix store optimise`, which links equal files of the whole Nix store and
  removes none

A branch is never low. With `--branch` only the matching git items are
planned.

`--pick KIND:NAME` removes exactly one low or medium item of the plan
after its own re-check, and can be repeated. It acts at once, also without
`--apply`. A high item is refused with
exit code 2, and a key that is not in the plan fails the run with exit
code 1, both before anything is removed. `pkgmgr gc --help` lists which
kinds act on a medium pick; the others are skipped. A pick of `nix-garbage`
runs `nix-store --gc`, which removes everything that is unused at that moment.

`--owners FILE` gives a JSON object that maps a `/tmp` path to the status
of the task that owns it. Only an entry whose task is done or stopped and
that is unchanged for 24 hours is low.
