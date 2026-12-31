# pull, push, clone and the other git commands

pkgmgr runs a git command in every selected repository, so one command
line works on many working copies.

```bash
pkgmgr status --all
pkgmgr pull --all
pkgmgr push --preview
```

| Command | Runs | Changes |
| --- | --- | --- |
| `pull` | `git pull`, after the `verified` check | the working copy |
| `push` | a signed push with leases to every push URL | the remotes |
| `clone` | a clone, by name or by address | adds the working copy |
| `status`, `diff`, `show` | the git command of that name | nothing |
| `add` | `git add` | the index |
| `commit` | `git commit` | adds a commit |
| `checkout` | `git checkout` | can discard uncommitted changes |
| `reset` | `git reset` | `--hard` deletes uncommitted changes |
| `revert` | `git revert` | adds a commit that undoes another |
| `rebase` | `git rebase` | rewrites commits |

`--preview` prints the command for each repository and changes nothing.
`status` starts no hook and no file monitor of a repository.

These commands take identifiers, `--all`, `--string` and `--category`.
They have no `--tag`. In a worktree or a clone inside a repository they act on
that inner working copy. See [Selecting repositories](../../concepts.md).

## Arguments for git

Everything after `-a` goes to git, word by word as you typed it:

```bash
pkgmgr pull --all -a --rebase
pkgmgr commit -a -m "Fix the typo"
```

No shell reads the words a second time, so the quotes of your own shell are
enough.

A repository whose directory is missing is skipped with a line on stdout. When
you named it, pkgmgr exits 1 at the end; under `--all` or a filter that alone
does not change the exit code.

A failure does not stop the other repositories. What pkgmgr prints and how it
exits depends on the command:

- `pull` and `push` print the reason, and a summary when they work on several
  repositories at the same time. They exit 1.
- `clone` prints a warning per repository and exits 1.
- The others print an `[ERROR]` line per repository and a summary at the end,
  both on stdout. They exit with the highest exit code of git.

## pull

`pull` runs `git pull` in each selected repository, several at the same
time. `-j N` sets how many; the default is the number of CPUs, at most 8. When
git or ssh asks for a password, one repository asks at a time, as with
[`update`](../repositories/install.md#update).

A config entry can name a `verified` commit or GPG keys. pkgmgr then fetches
first, checks the fetched commit and merges exactly that one. When it does not
match, pkgmgr asks before it goes on. Without a yes the repository is skipped
and the exit code is 1. `--no-verification` and `--preview` skip the check. See
[verified repositories](../repositories/config.md#verified-repositories).

When the entry pins keys and no commit, `pull` merges the
[newest signed state](../repositories/config.md#the-newest-signed-state)
instead of the newest commit, and names how many newer commits it left out.
They arrive with the next release. When the working copy has that state
already, `pull` says so and changes nothing. It never goes back. git brings no
new tags when you name a branch, as in `-a origin main`, so a release that only
its tag signs is not seen then. Without any signed version `pull` merges nothing,
asks nothing and exits 1, also with `--no-verification`.

When the pull of such a repository rebases and the server dropped commits that
your branch still has, it stops, because a rebase would bring them back. The
message holds the `git rebase --onto` command that keeps only your own commits.

## push

`push` is more than `git push`. Without an identifier it pushes the working
copy that holds the current directory, also when that is not in the config,
for example a worktree.

The current branch goes to the branch of the same name on every push URL of
one remote. That is the remote git is set to push the branch to, else the one
of its upstream, else `origin`. Tags stay local. Pass them on when you want
them there, for example with `-a --follow-tags`. Git hooks do not run.

`-j N` sets how many repositories are pushed at the same time. One of them asks
for a password at a time, as with `pull`.

### Signing

An unsigned newest commit is replaced by a signed copy before the push. That
changes its hash. A commit that the remote has already, on any branch or tag,
is pushed as it is.

An unsigned commit of somebody else is never signed. It stops the push.
`--no-sign` pushes both kinds as they are.

### When a push stops

pkgmgr overwrites nothing and stops when

- the remote has commits whose work your branch lacks, unless `--rewrite` is
  given. A merge or a change of white space that exists only there counts
- the newest commit has no good signature
- a setting in the git config of the repository itself could run a program or
  send the push elsewhere. The message names the setting

When one of several mirrors fails, the others are still pushed and the exit
code is 1.

### --rewrite

Use `--rewrite` after an amend, a squash or a dropped commit. pkgmgr reads
the branch of the remote during the push and replaces what is there at
that moment. A commit that someone else pushed after your last fetch is
replaced too. The lease only covers the short time between that read and
the push. So fetch and look at the remote branch first.

A mirror is still protected: pkgmgr does not overwrite a mirror that holds
commits which neither your branch nor the main address of the remote has.

### The dry run of push

`push --preview` connects to the remotes and makes the same checks. It then
prints the signing and the pushes instead of running them. It does not try to
sign, so a missing or unusable key shows only in the real push.

## clone

```bash
pkgmgr clone https://github.com/octocat/Spoon-Knife
pkgmgr clone mytool
```

`clone` clones each selected repository into
`<repositories>/<provider>/<account>/<repository>`. A repository that exists
is skipped. What follows `-a` goes to `git clone`, for example `-a --depth 1`.

An address starts with `https://`, `ssh://` or `git@`. When the clone is
there, pkgmgr adds the entry to your user config. When the config knows the
repository already, it only clones. When the clone fails, there is no new
entry. [config add](../repositories/config.md#add) names the addresses that are
refused.

`--clone-mode` is `ssh`, `https`, or `shallow`, which is https without older
commits. Without it the address decides, for a name the key
`clone_mode` of its config entry, else it is `ssh`. When an ssh clone fails,
pkgmgr asks whether to try https.

When the entry pins keys and no commit, `clone` checks out the
[newest signed state](../repositories/config.md#the-newest-signed-state). It
judges the commits first, so nothing of a newer one is checked out. A fresh
merge arrives with the next release. A `shallow` clone fetches the whole
history when its newest commit is not signed. Without a signed version the
clone is removed again and the exit code is 1, also with `--no-verification`.

When the entry pins a commit, pkgmgr compares the clone with it, unless
`--no-verification` is given. When it does not match, pkgmgr asks. Without a
yes the clone is removed again and the exit code is 1.

A clone that fails does not stop the others. pkgmgr then exits 1.
