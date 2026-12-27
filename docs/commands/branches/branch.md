# branch

`pkgmgr branch` opens, closes and removes branches of the repository that
holds the current directory, and prints the branches of every managed
repository.

| Subcommand | Does | Dry run |
| --- | --- | --- |
| `open [NAME] [--base BASE]` | creates a branch on top of the base and pushes it | none |
| `close [NAME] [--base BASE] [-f]` | merges a branch into the base and deletes it | asks first |
| `drop [NAME] [--base BASE] [-f]` | deletes a branch locally and on origin, without merging | asks first |
| `cleanup [--apply]` | removes merged branches that no worktree holds, locally and on the remotes | a plan until `--apply` |
| `cleanup --local [--apply]` | deletes only local merged branches | a plan until `--apply` |
| `purge` | deletes unmerged or dirty branches with their worktrees | asks per item |
| `tree` | writes the branches and worktrees of every managed repository | reads only |

Every cleanup is a dry run until `--apply`, and `--json` prints the plan
for other tools.

## open, close, drop

`open` fetches origin, checks out the base (default `main`), pulls it,
creates the branch and pushes it with upstream tracking. Without a name it
asks for one.

`close` merges the branch into the base with a merge commit, pushes the
base and deletes the branch locally and on origin. It takes the current
branch when no name is given. The base is `main`, or `master` when there
is no `main`. It asks before it starts; `-f` skips the question.

A base given with `--base` must exist. `open`, `close` and `drop` stop with
exit code 1 when it does not, and change nothing.

`close` stops before it changes anything when the file
`.github/repository.yml` of the repository closes the base branch for every
push. Merge the branch through a pull request then. It stops as well when your
local base has other commits that origin does not have, because it would push
them too. When git merges without an error but the branch is not in the base,
`close` pushes and deletes nothing.

`drop` deletes the branch locally and on origin without merging it. It
refuses the base branch, and a branch with commits that exist only on this
computer. Its question says how many commits are on no other branch or tag.
`-f` skips the question, not the checks.

When origin has several push addresses, `close`, `drop` and `cleanup` delete the
branch on each of these servers. It is fine when a server does not have the
branch. When a server still has it, has other commits of it or cannot be
checked, the command exits 1 and says so with its address. pkgmgr looks for the
branch only where it fetches, so it does not find one that is left on another
push address. Delete that one by hand: `git push --delete ADDRESS BRANCH`.

`close` and `drop` refuse a branch while origin has commits of it that your
local branch lacks. Any answer but yes changes nothing. Every refusal exits
1.

## cleanup

```bash
pkgmgr branch cleanup
pkgmgr branch cleanup --apply
pkgmgr branch cleanup --all --json
```

`cleanup` removes merged branches that no worktree holds, locally and on
the remotes. It first fetches every remote.

A branch counts as merged when its commits, or the same changes, are in the
default branch or in a `--merged-into` REF. It also counts when a pull request
brought it into the default branch or into such a REF, in the repository of
`origin` or in one that it is a fork of. A pull request into any other branch or
repository does not count. The plan names one of another repository, and
[`purge`](#purge) deletes such a branch.

These branches always stay:

- the default branch, `main`, `master` and every branch the server protects. A
  GitHub ruleset for all branches that leaves you out does not count, so you can
  still clean up where only others may not delete
- every `--merged-into` REF
- a branch below `archive/`
- a branch with an open pull request

When pkgmgr cannot read the pull requests of a GitHub repository, for example
without a token, it cannot see the open ones. Then it deletes only a local
branch that has no upstream and no copy on a remote, and whose commits are in
the default branch.

| Option | Meaning |
| --- | --- |
| `--apply` | execute the plan instead of only printing it |
| `--json` | print the plan as JSON |
| `--all` | scan every repository pkgmgr manages instead of the current one |
| `--branch NAME` | only this branch or worktree path; repeatable |
| `--exclude NAME` | skip this branch or worktree path; repeatable |
| `--merged-into REF` | also count an item as merged when its commits are in REF; REF is protected; repeatable |
| `--sizes` | measure the disk usage of each worktree into the plan |
| `--min-age HOURS` | skip items whose newest commit, worktree index or changed file is younger |

A REF has to be exactly one branch or remote-tracking ref. A repository where it
is something else, such as a tag or a sha, is refused. One without that REF gets
a warning.

Every branch is read again right before it is deleted. One that changed since
the plan is skipped.

| Exit code | Meaning |
| --- | --- |
| 0 | everything in the plan was done, or only the plan was printed |
| 1 | with `--apply`: an item failed, or one stayed because a fetch failed or git could not read it |
| 2 | a repository was refused, a `--branch` matches nothing, or `--apply` runs where pkgmgr cannot see the programs of the host |

## cleanup --local

```bash
pkgmgr branch cleanup --local
pkgmgr branch cleanup --local --apply
pkgmgr branch cleanup --local --json --merged-into origin/develop
```

`--local` deletes only local branches. It is meant for working clones and
their worktrees, not for a bare server repository.

### What it deletes

A branch is deleted when its tip is an ancestor of the remote-tracking
default or of a `--merged-into` REF. This also holds when the branch has an
upstream or a copy on a remote.

Each branch is deleted with `git update-ref --no-deref -d` against the sha
of the plan. Then its `branch.<name>` section is removed from the config
file of the repository itself
(`git config --file <git common dir>/config`). A section that cannot be
removed is noted on the done item.

### What it never does

`--local` reads no forge token. It never fetches, pushes or deletes a
remote branch. It runs no docker and no repository hook. It does not touch
a worktree, compose stack, volume or image. It does not refresh the branch
tree file; run `pkgmgr branch tree` again for that.

### The default branch

The default comes from `origin`, or from the only remote when there is no
`origin`. It is what the ref `refs/remotes/<remote>/HEAD` resolves to, else
`main`, else `master`. Every symref step must stay inside
`refs/remotes/<remote>/`, so the default is never a local branch or `HEAD`.

Without a default, for example with several remotes and no `origin`, the
repository is refused. This also holds under `--merged-into`.

### --merged-into

A `--merged-into` REF must name exactly one branch or remote-tracking ref,
as `git rev-parse --symbolic-full-name` resolves it, in every scanned
repository git can read. `X~0`, `X^0`, `X@{0}`, a sha, a range or an
unknown ref stops the run.

Under `--all`, a repository where git itself fails for another reason,
such as a broken config or a timeout, also stops the run at this check
with exit code 2 and no plan.

### Which repository

The repository is the one the current directory belongs to, also in a
submodule or with a separate git dir.

### Repositories that are refused

A refused repository is listed in the plan with its reason, and the run
goes on with the others. These are refused:

- a repository without a default branch, as described above
- one whose `refs`, `packed-refs`, `reftable`, `logs` or `logs/refs` is a
  symlink (git-new-workdir)
- one with a symlink anywhere below `refs/`, `reftable/` or `logs/refs/`,
  for example `refs/heads/team` linked to the heads of another repository
- one whose git dir is neither its git common dir nor directly under
  `<common>/worktrees/` (a registration moved elsewhere)
- one whose git output is not UTF-8
- one with an entry under `<git common dir>/worktrees/` that is no git
  dir, for example an empty leftover
- one that git or the filesystem fails on while planning, for example a
  dangling `.git` file under `--all`

One exception: when only the merge check of a single branch fails, for
example `git merge-base` on a missing object, that branch is kept with the
reason `merge check failed` and the repository is not refused.

### Branches that are kept

Each kept branch is shown with its reason. `--local` keeps:

- a symbolic branch
- every branch that a symbolic ref points to, anywhere under `refs/` (also
  a tag or a remote-tracking ref) or under `refs/worktree/` of the main
  worktree or of any registration
- a branch that is itself a `--merged-into` target
- a branch that a worktree holds, or that the HEAD of the main repository
  or of any `worktrees/<id>` registration names. This includes a
  registration that `git worktree list` omits or whose id is no valid ref
  name. It is read through `git --git-dir=<dir> symbolic-ref HEAD`, so it
  also works under reftable.
- a branch that a rebase or bisect in any worktree works on
- a branch that is merged only by patch or by pull request
- a branch whose `branch.<name>.deleteMerged` is false in the config of
  any worktree (also its `config.worktree` or an
  `includeIf "onbranch:..."` file) or in the system config file, as
  `git branch --delete-merged` keeps them
- the local upstream of any branch that stays, as `%(upstream)` of git
  resolves it in any worktree. This also covers the upstream of a branch
  that `--branch` or `--exclude` leaves out.

These holds are read through the git common dir, whichever worktree is
scanned. They are read only for a merged branch that no worktree has
checked out. A registration, symbolic ref, HEAD or state file that such a
read cannot read refuses the repository.

One difference to `git branch --delete-merged`: git also keeps a branch
whose push would update its own upstream. `--local` does not.

### How git is called

Every git call of `--local` runs without any inherited `GIT_*` variable
except `GIT_CEILING_DIRECTORIES`. That variable only narrows the search
for the repository, so a directory below a ceiling is never resolved to
the repository above it.

Only the config reads of `deleteMerged` and of the upstreams run twice,
both with the system config:

1. once with the caller's `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`,
   `GIT_CONFIG_PARAMETERS` and `GIT_CONFIG_COUNT` with its
   `GIT_CONFIG_KEY_<n>` and `GIT_CONFIG_VALUE_<n>`
2. once without any of them, without `XDG_CONFIG_HOME` and with `HOME` set
   to the passwd home

A branch that either read keeps stays. So the environment can add keeps
but never remove one.

### Order and re-checks

A branch is deleted before its planned local upstream.

Right before each delete pkgmgr reads again: the holds of the branch, then
its `deleteMerged` and the local upstreams of every branch still present,
then the holds once more. A branch that a hold or the config now keeps is
skipped as changed since the plan. So is each branch of a local upstream
cycle of two or more branches. Only a hold that starts between the two reads
of the holds ends as a failed item, and the run exits 1.

When a repository vanishes, moves or stops being readable, or its default
or a `--merged-into` target stops resolving during the run, its later
items are skipped with that reason and the plan is still printed.

Known gaps: a hold that starts between the last read and the
`update-ref -d`, or a config change between the config read and the
`update-ref -d`, is not seen. A branch that is its own upstream is not
kept by that upstream.

### Output and exit codes

The plan, refused repositories included, is printed, as JSON with
`--json`.

| Exit code | Meaning |
| --- | --- |
| 0 | nothing failed and no repository was refused |
| 1 | an item failed |
| 2 | no item failed, and a repository was refused |

The run stops with a message on stderr, no plan and exit code 2 in these
cases:

- without `--all`, the current directory is not inside a git repository,
  or git cannot find or read the repository for another reason
- without `--all`, its git dir is neither its git common dir nor directly
  under `<common>/worktrees/`
- without `--all`, its main worktree belongs to another repository
  (`core.worktree`)
- without `--all`, its path is not UTF-8
- `--apply` outside the host PID namespace
- a `--merged-into` REF that is refused as described above
- a `--branch` that matches no item, also one that exists only on a
  remote. When a refused repository has a branch or worktree of that name,
  or cannot list them, the plan is printed instead

A ref name that is not UTF-8 does not stop the run: the repository is
refused and listed in the plan.

## purge

```bash
pkgmgr branch purge --branch feature/old
```

`pkgmgr branch purge` deletes unmerged or dirty branches with their
worktrees, locally and on the remotes. It asks before each item. The question
names what is lost: the commits that are not in the default branch, changed
files, ignored files that look like a secret, and the volumes of a stopped
compose stack. It counts your own changes beside a submodule, and names each
other git checkout in the worktree. Without a yes the item stays. So does a
worktree with a locked one in it.

An item that must not go is printed with its reason and not asked about, for
example one with a running stack or an open pull request. When the fetch of a
repository fails, nothing is deleted there.

`purge` takes `--all`, `--branch`, `--exclude`, `--merged-into`, `--sizes` and
`--min-age` as `cleanup` does, and has the same exit codes. After it removed a
compose stack it also runs the
[host-wide docker cleanup](gc.md#host-wide-docker-cleanup).

## tree

```bash
pkgmgr branch tree
pkgmgr branch tree --format yaml --output ~/branches.yml
```

`tree` writes the branches and worktrees of every managed repository with
their cleanup state. It does not fetch. `--format` is `json` (default) or
`yaml`. `--output FILE` writes to the file atomically instead of stdout.

Every item carries `flow`: `{"pull", "push", "source"}`, or `null` without
a worktree or a flow. Flow warnings join the `warnings` of the repository.
See [worktree](worktree.md#merge-flow).
