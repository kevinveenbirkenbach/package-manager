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
`--min-age` as the two cleanups do.

## Host-wide docker cleanup

When `--apply` removed at least one item, pkgmgr also runs
`docker image prune -f` and `docker builder prune -f`. Both act on the
whole host, not only on the repository: they remove dangling images and
unused build cache.

They are skipped when the containers of docker cannot be listed, or when
a repository was refused. The same holds for `worktree cleanup --apply`,
for `branch cleanup --apply` without `--local`, and for `branch purge`.

## gc --report

`--report` prints a disk inventory and changes nothing:

- the size of each worktree
- every worktree with uncommitted changes or one that cannot be read,
  with a flag that says whether its content already exists in a ref
- the children of each `--root` directory
- core dumps
- docker usage, with `--docker`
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

`--apply` removes exactly the low items of that plan and needs
`--risk low`. With `--branch` only the matching git items are planned.

`--pick KIND:NAME` removes exactly one low or medium item of the plan
after its own re-check, and can be repeated. A high item is refused with
exit code 2, and a key that is not in the plan fails the run with exit
code 1, both before anything is removed. `pkgmgr gc --help` lists which
kinds act on a medium pick.

`--owners FILE` gives a JSON object that maps a `/tmp` path to the status
of the task that owns it. Only an entry whose task is done or stopped and
that is unchanged for 24 hours is low.
