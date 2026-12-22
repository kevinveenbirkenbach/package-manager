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

1. pulls
2. raises the version in `pyproject.toml`, `flake.nix`, `Cargo.toml`,
   `PKGBUILD`, the RPM spec and `debian/changelog`, where they exist
3. adds an entry to `CHANGELOG.md`
4. commits and creates the tag `vX.Y.Z`
5. pushes the branch and the tag to every push URL
6. moves the tag `latest` to the release with a forced push, when the
   release is the highest version
7. runs [`pkgmgr publish`](publish.md), unless `--no-publish` is given

Without an identifier the release runs in the working copy that holds the
current directory, also when that is a worktree.

## Before it changes something

In a terminal pkgmgr first prints a dry run and asks before it does the
release. Without a terminal, or with `--force`, it releases at once.

`--preview` prints the dry run and stops.

Tracked changes that are not committed stop the release.

`--list` prints the selected repositories and stops.

## Arguments

The release type `major`, `minor` or `patch` comes first, before the
identifiers. It is required, with one exception: `pkgmgr release --retry`
without an identifier. A missing type is a usage error with exit code 2.

| Option | Meaning |
| --- | --- |
| `-m TEXT` | text of the changelog entry and of the tag. Without it pkgmgr opens `$EDITOR`, or `nano`, in a terminal, and writes `Release X.Y.Z` without one |
| `--close` | after the release, merge the branch into `main`, or `master` when there is no `main`, push it and delete the branch locally and on origin. Asks first. Does nothing on `main` or `master` |
| `-f`, `--force` | release at once, without the dry run and its question. Under `--close` it skips the first of the two questions about the branch |
| `--no-publish` | skip `pkgmgr publish` |
| `--expect-tree TREE` | refuse unless the tree of HEAD (`git rev-parse HEAD^{tree}`) equals this full sha after the pull and before any file is written |
| `--retry` | finish a release whose push or upload failed |

## When a release fails half way

A release can fail after the tag exists, for example when a push or the
upload is refused. Run it again with `--retry`:

```bash
pkgmgr release --retry
pkgmgr release patch mytool --retry
```

`--retry` pushes the branch and the version tag on HEAD again, moves
`latest`, and runs publish unless `--no-publish` is given. It changes no
file and creates no tag. With an identifier the release type must still
be written, because the first word is read as the type. It is ignored.
