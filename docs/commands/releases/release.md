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
3. adds an entry to `CHANGELOG.md`, and moves the releases beyond the seventh
   into files of their own, where [`docs/changelog/`](#older-releases) exists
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
- a `MIRRORS` file that cannot be used, names several PyPI projects or another one
  than `pyproject.toml`, unless `--no-publish` is given
- a `.github/repository.yml` that closes the main branch for every push, when
  the release would push there
- a ruleset on GitHub that takes changes of the branch only through a pull
  request, when the account that pushes may not bypass it. With `--close` the main
  branch counts too
- a changelog entry that `markdownlint-cli2` refuses, when that is installed
- a text without [the form](#the-form-of-the-text) that goes with
  `docs/changelog/`, or an older release that cannot move there

`markdownlint-cli2` applies the rules of the repository, but starts no program of
it. Of a `.markdownlint-cli2.jsonc` it takes the part `config` alone. Where the
rules are a program themselves, such as `.markdownlint.cjs`, a few rules of
pkgmgr apply instead, and a warning says so.

pkgmgr asks GitHub for these rulesets just before a real release. `--preview`,
`--prepare`, `--finish` and `--retry` do not ask. Only a token shows whether you
may bypass a ruleset. Without one, pkgmgr says that GitHub may refuse the push and
goes on. It also goes on when GitHub does not answer. The older branch protection
is not part of the answer, so name it in `.github/repository.yml`. Before
`--close` merges and deletes the branch, pkgmgr asks about the main branch once
more. Without a clear answer the release is done and the branch stays.

GitHub answers for the account of the token, and the message names that account.
The push can go out as another one. To find out, pkgmgr signs in to GitHub once
with the ssh key or the stored password that git uses, without a question to you.
When it is another account, pkgmgr names both and goes on, and GitHub decides at
the push. When it cannot tell, the answer counts.

The next version follows the highest version tag of the server and of the commits
of your branch. When your checkout has that tag already, the version is left out.

## Arguments

The release type `major`, `minor` or `patch` comes first, before the
identifiers. It is required, except with `--retry` and `--finish`. A missing
type is a usage error with exit code 2.

| Option | Meaning |
| --- | --- |
| `-m TEXT` | text of the changelog entry and of the tag. Without it pkgmgr opens `$EDITOR`, or `nano`, in a terminal, and writes `Release X.Y.Z` without one. Where `docs/changelog/` exists, a text is needed and has [a form](#the-form-of-the-text) |
| `--close` | after the release is published, merge the branch into `main`, or `master` when there is no `main`, push that and delete the branch here and on origin. Asks once first. Does nothing on `main` or `master` |
| `-f`, `--force` | release at once, without the dry run and its question. Also answers the question of `--close` with yes |
| `--no-publish` | skip `pkgmgr publish` |
| `--prepare` | first step of a [release through a pull request](#release-through-a-pull-request) |
| `--finish` | second step of it, on the main branch after the merge |
| `--expect-tree TREE` | refuse unless the tree of HEAD (`git rev-parse HEAD^{tree}`) equals this full sha after the pull and before any file is written |
| `--retry` | finish a release whose push or upload failed |
| `--release TAG` | with `--retry`: the version tag of HEAD to release |

Without a yes to `--close`, without a terminal, or when closing fails, the
release stays done, the branch stays and the exit code is 1.

## Older releases

Create the folder `docs/changelog/` with a `README.md` in it, and `CHANGELOG.md`
keeps the newest seven releases from the next release on. Each older one moves
into a file of its own, such as `docs/changelog/001.002.003-2026-01-31.md`, and
`CHANGELOG.md` ends with a list of these files. The first run moves all of them
at once. A repository without the folder keeps every release in `CHANGELOG.md`.

The files are part of the release commit, and `--prepare` stages them with the
version. A release that fails takes them back. Only files with such a name
directly in the folder count: a page in `docs/changelog/details/` never moves
and is never listed.

The text of a release moves as it is, so link from it with a full `https://`
address: a link such as `docs/page.md` leads nowhere from the new file. The
addresses of links at the end of `CHANGELOG.md`, such as `[1.2.3]: https://…`,
stay there, and a file gets those its release refers to.

A release stands in one place, so pkgmgr stops before its first change when

- `CHANGELOG.md` names a version twice, or one that has a file already, or the
  folder holds two files of one version
- the heading of an older release has no date, because its file is named after
  it
- `.gitignore` covers a file, git does not know one, or one was deleted without
  staging that
- the folder lies behind a symbolic link
- another section, such as `## License` or a release without brackets, or the
  address of a link that others use, would move together with the release above
  it
- a release stands in a code block, such as below one that nobody closed
- the list of the older releases holds a line that is not the plain link to a
  file, because each release writes that list anew

### The form of the text

Where the folder exists, the text of a release has a form. One sentence stands
first. The groups follow in this order, each only when it has a point:
`⚠️ Breaking:`, `✨ Added:`, `🔧 Changed:`, `🐛 Fixed:`, `🔒 Security:`,
`🗑️ Removed:`, `⬆️ Upgrade notes:`, `👥 Contributors:`. The people are always
named.

```text
READMEs now welcome you: quality checks picture, diagram and length.

✨ Added:

- README: a missing picture or diagram is reported

🐛 Fixed:

- Audit: a folder with a space in its name is read

👥 Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): README, audit
```

Each point below the people has a link that starts with `https://`. The other
groups show at most 25 points together; a page in `docs/changelog/details/` can
hold all of them. A line below a point that starts with two spaces goes on with
it.

When something differs, pkgmgr names each line and what to write there, and
changes nothing, also with `--preview` and `--prepare`. The editor opens again
with your text. `--finish` checks the entry before it sets the tag. pkgmgr never
rewrites a text into this form.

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
main got meanwhile. The package is built from that tip too, whatever is checked
out. A squash or a rebase loses that commit. When main had a
version before the merge that the tested branch lacks, there is no tag, because
an installation would lose that version. The version tags of the server count
there, also those that your checkout does not have yet. The same counts for a
state of main that is signed with a key your config pins for the repository.
Merge main into the branch and test again.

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
pkgmgr release --retry --release v1.2.3
```

`--retry` pushes the branch and the version tag on HEAD again, moves
`latest`, runs publish unless `--no-publish` is given, and closes the branch
with `--close`. It changes no file and creates no version tag. With an
identifier the release type must still be written, because the first word is
read as the type. It is ignored.

With several version tags on HEAD the version that `CHANGELOG.md` names first
counts, or the highest tag when HEAD does not have that one. `--release` names
another one. A repository whose HEAD does not have it fails. The other tags stay
in your checkout.

With `--all` or a filter, `--retry` and `--finish` ask before they upload to a PyPI
project that your config does not name, as [`pkgmgr publish`](publish.md) does.

When only the upload failed, `pkgmgr publish` repeats just that. When `--finish`
tagged a commit that is not checked out, switch to the tag first. The output names
the commands, with `--release` when the commit has another version tag of your
own.
