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
| `push` | a signed push with leases to every push URL of origin | the remotes |
| `clone` | a clone from the URL in the config | creates the working copy |
| `status`, `diff`, `show` | the git command of that name | nothing |
| `add` | `git add` | the index |
| `commit` | `git commit` | adds a commit |
| `checkout` | `git checkout` | can discard uncommitted changes |
| `reset` | `git reset` | `--hard` deletes uncommitted changes |
| `revert` | `git revert` | adds a commit that undoes another |
| `rebase` | `git rebase` | rewrites commits |

`--preview` prints the command for each repository and runs nothing. Two
limits apply: `clone --preview` still creates the parent directory of the
working copy, and `push --preview` skips the check that can refuse a push.

These commands take identifiers, `--all`, `--string` and `--category`.
They have no `--tag`. See [Selecting repositories](../concepts.md).

## Arguments for git

Everything after `-a` goes to git:

```bash
pkgmgr pull --all -a --rebase
pkgmgr commit -a -m '"Fix the typo"'
```

For every command except `pull`, `push` and `clone`, the words after `-a`
are joined with spaces and run through the shell. An argument that holds a
space therefore needs its own quotes inside the quotes of your shell, as
the commit message above shows.

A repository whose directory is missing is skipped with a line on stdout.
That alone does not change the exit code: when every other repository
succeeds, pkgmgr exits 0.

For the commands that go through the shell, a failure is printed on
stdout: one `[ERROR]` line per repository and a summary at the end. pkgmgr
then exits with the highest exit code.

## pull

`pull` runs `git pull` in each selected repository, several at the same
time. `-j N` sets how many; the default is the number of CPUs, at most 8.

A config entry can name a `verified` commit or GPG keys. When the head of
the remote or the signing key of the newest commit does not match, pkgmgr
asks before it pulls. `--no-verification` and `--preview` skip the
question.

A failed pull does not stop the others. pkgmgr then exits 1.

## push

`push` is more than `git push`:

- Without an identifier it pushes the working copy that holds the current
  directory, also when that is not in the config, for example a worktree.
- An unsigned newest commit that is not pushed yet is replaced by a signed
  copy. That changes its hash. `--no-sign` pushes it as it is.
- The current branch goes to every push URL of origin.
- Every push uses `--force-with-lease`. pkgmgr refuses to drop commits
  that a remote already has, unless `--rewrite` is given.

`-j N` sets how many repositories are pushed at the same time.

### --rewrite

Use `--rewrite` after an amend, a squash or a dropped commit. pkgmgr reads
the branch of the remote during the push and replaces what is there at
that moment. A commit that someone else pushed after your last fetch is
replaced too. The lease only covers the short time between that read and
the push. So fetch and look at the remote branch first.

A mirror is still protected: pkgmgr does not overwrite a mirror that holds
commits which neither your HEAD nor origin has.

### What a dry run of push leaves out

`push --preview` prints the signing and the push commands. It does not
check whether the remote holds commits that the push would drop. The real
push can therefore still be refused.

## clone

`clone` clones each selected repository into
`<repositories>/<provider>/<account>/<repository>`. The URL comes from the
config entry, so this is not `git clone URL`. A repository that exists is
skipped. `-a` has no effect here.

`--clone-mode` is `ssh` (default), `https`, or `shallow`, which is https
with only the newest commit. After the clone pkgmgr compares the result
with the `verified` entry, unless `--no-verification` is given.

When an ssh clone fails, pkgmgr asks whether to try https. A clone that
fails is reported as a warning on stdout, and pkgmgr goes on with the next
repository and still exits 0. Check the output, or run `pkgmgr list` to
see which working copies are missing.
