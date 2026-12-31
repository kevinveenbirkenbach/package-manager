# release

`pkgmgr release` raises the version of a repository, tags it, pushes it
and publishes it.

```bash
pkgmgr release patch --preview
pkgmgr release minor -m "Add the export command"
pkgmgr release patch mytool --no-publish
```

## What a release does

For each selected repository, on the branch that is checked out, pkgmgr:

1. pulls, without a merge or a rebase
2. raises the version in `pyproject.toml`, `flake.nix`, `Cargo.toml`,
   `PKGBUILD`, the RPM spec and `debian/changelog`, where they exist
3. adds an entry to `CHANGELOG.md`
4. commits and creates the tag `vX.Y.Z`
5. pushes the branch and the tag to every push URL, both or none of them
6. moves the tag `latest` to the release with a forced push, when the
   release is the highest version
7. runs [`pkgmgr publish`](publish.md), unless `--no-publish` is given
8. closes the branch, when `--close` is given

Without an identifier the release runs in the working copy that holds the
current directory, also when that is a worktree.

A repository that fails does not stop the others. pkgmgr then exits 1.

## Before it changes something

In a terminal pkgmgr first prints a dry run and asks before it does the
release. A no changes nothing and exits 1. Without a terminal, or with
`--force`, it releases at once. `--prepare` never asks. `--retry` pushes at
once and asks only before `--close` closes the branch.

`--preview` prints the dry run and stops, also with these two. `--list`
prints the selected repositories and stops.

These stop a release before its first change:

- tracked changes that are not committed
- a file the release writes that somebody changes while the editor is open, that
  a link leads out of the repository, or that a link or `pyproject.toml` names
  and git does not track
- a tag that is on another commit on the server, when no branch has the commit
  of yours. The message names the command that keeps it under another name
- a next version that has become another one since you confirmed it
- a `MIRRORS` file that cannot be used or names several PyPI projects, unless
  `--no-publish` is given
- a `.github/repository.yml` that closes the main branch for every push, when
  the release would push there
- a ruleset on GitHub that takes changes of the branch only through a pull
  request, when you may not bypass it. With `--close` the main branch counts too
- a changelog entry that `markdownlint-cli2` refuses, when that is installed

That check applies the rules of the repository, but starts no program of it. Of
a `.markdownlint-cli2.jsonc` it takes the part `config` alone. Where the rules
are a program themselves, such as `.markdownlint.cjs`, a few rules of pkgmgr
apply instead, and a warning says so.

pkgmgr asks GitHub for these rulesets just before a real release. `--preview`,
`--prepare`, `--finish` and `--retry` do not ask. Only a token shows whether you
may bypass a ruleset. Without one, pkgmgr says that GitHub may refuse the push and
goes on. It also goes on when GitHub does not answer. The older branch protection
is not part of the answer, so name it in `.github/repository.yml`.

The next version follows the highest version tag of the server and of the commits
of your branch. When your checkout has that tag already, the version is left out.

## Arguments

The release type `major`, `minor` or `patch` comes first, before the
identifiers. It is required, except with `--retry` and `--finish`. A missing
type is a usage error with exit code 2.

| Option | Meaning |
| --- | --- |
| `-m TEXT` | text of the changelog entry and of the tag. Without it pkgmgr opens `$EDITOR`, or `nano`, in a terminal, and writes `Release X.Y.Z` without one |
| `--close` | after the release is published, merge the branch into `main`, or `master` when there is no `main`, push that and delete the branch here and on origin. Asks once first. Does nothing on `main` or `master` |
| `-f`, `--force` | release at once, without the dry run and its question. Also answers the question of `--close` with yes |
| `--no-publish` | skip `pkgmgr publish` |
| `--prepare` | first step of a [release through a pull request](#release-through-a-pull-request) |
| `--finish` | second step of it, on the main branch after the merge |
| `--expect-tree TREE` | refuse unless the tree of HEAD (`git rev-parse HEAD^{tree}`) equals this full sha after the pull and before any file is written |
| `--retry` | finish a release whose push or upload failed |

Without a yes to `--close`, without a terminal, or when closing fails, the
release stays done, the branch stays and the exit code is 1.

## Release through a pull request

Where the main branch changes only through pull requests, a release takes two
steps and never pushes to main.

```bash
pkgmgr release minor --prepare
pkgmgr release --finish
```

1. Run `--prepare` on the branch of the pull request. It writes the next
   version and its changelog entry and stages them, so they are reviewed and
   tested with the change. It commits, tags and pushes nothing.
2. After the merge, run `--finish` on the main branch. It puts the version tag
   on the merged commit, pushes only that tag, moves `latest` and publishes.
   Version and text come from `CHANGELOG.md`.

The main branch can stay open while you test a release on a branch of its own.
Merge that branch with a merge commit, and name the tree you tested:

```bash
pkgmgr release --finish --expect-tree TREE
```

The tag then marks the tip of the merged branch, without the other work that
main got meanwhile. A squash or a rebase loses that commit. When main had a
version before the merge that the tested branch lacks, there is no tag, because
an installation would lose that version. The same counts for a state of main
that is signed with a key your config pins for the repository. Merge main into
the branch and test again.

A version tag that somebody else has put on a commit outside of main stops
`--finish`. Compare that commit, then name its tree with `--expect-tree`.

The [release documentation](../../../src/pkgmgr/actions/release/README.md)
says what happens when main has moved on, when two pull requests brought a
version, or when the server refuses something.

## When a release fails half way

When a step before the push fails, or you press Ctrl-C there, pkgmgr takes back
the version, the commit and the tag. It ends with the command that tries again,
with your text in it. Edits of other files are never part of the release commit
and stay as they are. An edit of a file that the release writes stops it, and
stays too.

Work of somebody else is never taken back. When another branch or tag has the
release commit by then, or a newer commit is on top of it, the commit stays, and
so does a change that somebody made to one of its files. The message then names
the command that takes the version back. Run that one before you try again.

When somebody else has pushed the branch or the same version meanwhile, it does
the same, as long as no server has your version. When the push or the upload is
refused for another reason, or Ctrl-C stops it, commit and tag stay. Run it again
with `--retry`:

```bash
pkgmgr release --retry
pkgmgr release patch mytool --retry
```

`--retry` pushes the branch and the version tag on HEAD again, moves
`latest`, runs publish unless `--no-publish` is given, and closes the branch
with `--close`. It changes no file and creates no version tag. With an
identifier the release type must still be written, because the first word is
read as the type. It is ignored.

With `--all` or a filter, `--retry` and `--finish` ask before they upload to a PyPI
project that your config does not name, as [`pkgmgr publish`](publish.md) does.

When only the upload failed, `pkgmgr publish` repeats just that.
