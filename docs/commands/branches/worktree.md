# worktree

`pkgmgr worktree` creates git worktrees in a fixed place, records how each
one is merged, and removes the ones that are finished.

| Subcommand | Does | Dry run |
| --- | --- | --- |
| `up <branch>` | checks a branch out as a worktree and prepares it | none |
| `flow [PATH]` | shows the merge flow of the worktree at `PATH`, default `.` | reads only |
| `flow set [PATH]` | replaces both lists of the merge flow | none |
| `flow clear [PATH]` | removes the merge flow | none |
| `cleanup` | removes clean worktrees whose commits are merged or pushed | a plan until `--apply` |
| `orphans` | lists merged and abandoned branches and worktrees | fetches, changes no branch or worktree |

[What a cleanup keeps](#what-a-cleanup-keeps) lists the work that no cleanup
removes.

The [agent skills](https://github.com/kevinveenbirkenbach/skills) wrap
these commands. See [AGENTS.md](../../../AGENTS.md) for the split.

## up

```bash
pkgmgr worktree up feature/x
pkgmgr worktree up feature/x --base origin/main --pull origin/main --push main
pkgmgr worktree up feature/x --path /srv/sandbox/x --json
```

`up` checks the branch out under
`<directories.worktrees>/<host>/<owner>/<repo>/<branch>`, or at `--path`.
It assigns a free slot, records the merge flow and runs the pinned
`worktree-init` hook. The branch is created when it exists nowhere.

| Option | Meaning |
| --- | --- |
| `--base REF` | start point of a new branch; the default branch of origin when left out |
| `--path DIR` | exact path of the worktree instead of the standard one |
| `--pull REF` | a ref for the pull list of the merge flow; repeat the option for more |
| `--push BRANCH` | a branch for the push list of the merge flow; repeat the option for more |
| `--json` | print the result as JSON |

`--pull` and `--push` take one value each. Write `--pull a --pull b`, not
`--pull a b`.

## Hooks

Two hooks exist: `worktree-init`, which `up` runs, and `worktree-fini`,
which `cleanup` runs before it removes a worktree.

A hook runs only when the `worktree_hooks` config pins its command under
the `<provider>/<account>/<repository>` of a repository managed in the
pkgmgr config, and only for the directory of that repository. The URL of
origin, which the config of the repository itself sets, never selects a
pin.

```yaml
worktree_hooks:
  github.com/owner/repository:
    worktree-init: [/opt/tools/prepare, "{path}", "{slot}"]
    worktree-fini: [/opt/tools/tear-down, "{path}"]
```

`{path}` is replaced in the command. `{slot}` is replaced for
`worktree-init` only; `worktree-fini` gets no slot.

A `worktree-init` or `worktree-fini` target in the Makefile of the repository
is reported, never run, because an agent may have written it.

The pinned program must be an absolute path, or a command that root owns
on a `PATH` entry that root owns and that no group or other user can
write, up to `/`. So a binary planted in a directory a user can write,
such as a virtualenv, never runs. When no `PATH` entry qualifies, pkgmgr
looks in the entries of the default path of the system that qualify.

The Nix store never counts: it is group-writable, and any user can have
the daemon build content there that root owns. Pin an absolute path on
Nix.

A bare name runs as the resolved file that was checked.

Inside a user namespace other than the initial one, root means the
overflow uid. The files of the real root show under it there, as do those
of every other unmapped owner. Outside such a namespace a directory on a
nosuid mount, where udisks2 and FUSE put user mounts, never counts as
owned by root.

The hook runs with stdin closed, with only those `PATH` entries and with a
timeout of 30 minutes.

A pinned command that reads repository files, such as `make` or a script
in the repository, trusts the content of the worktree, tracked or ignored.

## Merge flow

Every worktree can carry a merge flow that scripts and skills read:

- `pull` lists the refs merged into the branch, in order, before a gate,
  deploy or merge.
- `push` lists the branches the branch is merged into, in order, when it
  is finished. The operator then pushes each one.

The flow lives in `pkgmgr/flow.yml` inside the git directory of the
worktree itself: `.git` of the main worktree, `<common>/worktrees/<id>` of
a linked one. So it is never committed and goes with the worktree.

```yaml
version: 1
branch: feature/x
pull:
  - origin/main
  - store-i18n
push:
  - feature/iam-profile-rbac
  - production
```

`branch` is the branch the flow was set on. Another current branch shows
as a warning.

### What up records

`worktree up` records `--pull` and `--push`. Without them:

- For a new branch, pull is the base the worktree came from, and push is
  the local branch of that base (`origin/main` gives `main`).
- For a branch that exists already, locally or as `origin/<branch>`, pull
  is `--base` when given, else the default branch of origin.
- When the base is no valid branch name, for example `HEAD~1`, no flow is
  recorded and a warning is printed.

### flow set and flow clear

```bash
pkgmgr worktree flow
pkgmgr worktree flow set --pull origin/main --push main
pkgmgr worktree flow set . --no-pull --push production
pkgmgr worktree flow clear
```

`flow set` needs each list or its `--no-pull` or `--no-push`. It writes
atomically into a `pkgmgr/` directory of mode 0700.

Every entry must pass `git check-ref-format --branch` and must not start
with `-`. A remote-tracking name such as `origin/main` passes. An invalid
name exits 2 and writes nothing.

A flow file that is a symbolic link, no regular file, larger than 64 KiB
or malformed reads as `invalid`, with empty lists and a warning. It is
never followed.

### flow --json

`flow --json` prints these keys:

| Key | Value |
| --- | --- |
| `worktree`, `git_dir` | absolute paths |
| `branch` | the current branch, `null` when detached |
| `flow_branch` | the `branch` of the file |
| `pull`, `push` | the two lists |
| `source` | `file`, `none` or `invalid` |
| `warnings` | a list of texts |

It exits 0 also without a flow, and 2 when `PATH` is not a git worktree.

`pkgmgr branch tree` shows the flow of every item; see
[branch](branch.md#tree).

## cleanup

```bash
pkgmgr worktree cleanup
pkgmgr worktree cleanup --apply
```

`cleanup` removes clean worktrees whose commits are merged or pushed. For
each one it

1. runs the pinned `worktree-fini` hook
2. removes the containers and images of its stopped compose stack, and in
   some cases [the volumes with their data](#volumes-of-a-compose-stack)
3. removes the directory of the worktree
4. deletes the index that codebase-memory-mcp keeps for that directory, when
   there is one

The branch stays.

It is a dry run until `--apply`, and `--json` prints the plan for other
tools. It takes `--all`, `--branch`, `--exclude`, `--merged-into`,
`--sizes` and `--min-age` as [branch cleanup](branch.md#cleanup) does.

Every worktree is read again right before it is removed, and once more after
its hook ran. One that changed is skipped.

With `--apply` it exits 1 when an item failed, or when one stayed because a
fetch failed, docker did not answer or git could not read it. The other exit
codes are those of [branch cleanup](branch.md#cleanup).

After it removed a compose stack, `cleanup` also prunes docker images and
build cache on the whole host. See
[Host-wide docker cleanup](gc.md#host-wide-docker-cleanup).

Removal walks to the worktree without following a symbolic link and skips
a worktree path that is not its own realpath. A worktree that holds files of
another user is removed by `rm -rf` inside a docker container, after the same
check. That container mounts the parent directory and removes only the
worktree in it.

### What a cleanup keeps

`worktree cleanup` and `gc` keep a worktree, and the plan says why, while

- it has a commit that is neither merged nor on a remote, an untracked file
  or an edit, also one hidden behind `skip-worktree` or `assume-unchanged`
- it has a submodule, or still the git history of one that was removed from
  it, because nothing checks those commits
- a rebase, merge, cherry-pick, revert or bisect stopped half way in it
- its compose stack is not stopped, or has containers outside the worktree
- a program runs in it
- its branch has an open pull request, or one goes into it
- it is locked. A lock that names a process (`pid N`) counts only while that
  process runs
- the pull requests of its GitHub repository cannot be read, for example
  without a token, or docker does not answer
- it is the main worktree, or younger than `--min-age`
- it holds an ignored file nothing brings back: one with the name of a secret
  (`.env`, `*.key`, `*token*` and more), another checkout, or a directory
  that cannot be read. `node_modules`, `__pycache__`, a virtualenv and every
  directory with a `CACHEDIR.TAG` do not count
- a file system is mounted at or below it

A project that generates its `.env` would keep every worktree that way. Pin
such a path in the pkgmgr config. Exactly the named paths, relative to the
worktree, may then go with it:

```yaml
worktree_hooks:
  github.com/owner/repository:
    worktree-disposable: [.env]
```

### Volumes of a compose stack

The volumes of a stopped stack go only together with a merged branch, and only
when no other checkout can own them. Docker finds volumes by the project name
alone. So all of these must hold:

- the project has the name Compose gives the folder of the worktree
- all containers of the project were started in that folder
- no other checkout of the repository has a folder of that name

Otherwise the containers go and the volumes stay.
[`branch purge`](branch.md#purge) also takes the volumes of an unmerged
branch, by the same rule, and names them in its question.

## orphans

```bash
pkgmgr worktree orphans --stale-days 30 --top 10
```

`orphans` lists merged and abandoned branches and worktrees with a
proposal for each. It fetches every remote first and drops the refs of
branches that are gone there. `--stale-days` and `--top` are required.

| Option | Meaning |
| --- | --- |
| `--stale-days DAYS` | unfinished work idle for longer counts as stale-open |
| `--top N` | rows per class in the text table; 0 prints the counts only |
| `--json` | print every row as JSON |

It also takes `--all`, `--branch`, `--exclude`, `--merged-into` and
`--sizes`.
