# Release Action

This module implements the `pkgmgr release` workflow.

It provides a controlled, reproducible release process that:

- bumps the project version
- updates all supported packaging formats
- creates and pushes Git tags
- optionally maintains a floating `latest` tag
- optionally closes the current branch

The implementation is intentionally explicit and conservative to avoid
accidental releases or broken Git states.

---

## What the Release Command Does

A release performs the following high-level steps:

1. Synchronize the current branch with its upstream (fast-forward only)
2. Determine the next semantic version
3. Update all versioned files
4. Commit the release
5. Create and push a version tag
6. Optionally update and push the floating `latest` tag
7. Publish to PyPI if the `MIRRORS` file names a project (unless `--no-publish`)
8. Optionally close the current branch

All steps support **preview (dry-run)** mode.

---

## Supported Files Updated During a Release

If present, the following files are updated automatically:

- `pyproject.toml`, or the module it names for the version
- `CHANGELOG.md`
- `flake.nix`
- `PKGBUILD`
- `package-manager.spec`
- `debian/changelog`

Missing files are skipped gracefully.

Where the folder `docs/changelog/` exists, `CHANGELOG.md` keeps the newest seven
releases. Each older one moves into `docs/changelog/MMM.mmm.ppp-YYYY-MM-DD.md`
in the same commit, and a list at the end of `CHANGELOG.md` names these files.
There the text of a release has
[a form](../../../../docs/commands/releases/release.md#the-form-of-the-text), and
[requirement 017](../../../../docs/requirements/017-older-releases-in-files-of-their-own.md)
holds the reasons.

---

## Git Safety Rules

The release workflow enforces strict Git safety guarantees:

- A `git pull --ff-only` is executed **before any file modifications**
- No merge commits are ever created automatically, except by `--close`
- Only the current branch and the newly created version tag are pushed, both or
  none of them: a server that refuses the branch gets no tag either
- `git push --tags` is intentionally **not** used
- The floating `latest` tag is force-pushed only when required
- Tags follow the server, and a replaced one is named with the commit it was on.
  A tag that alone holds a commit is never replaced: the release stops and prints
  the command that keeps it under another name
- A commit that somebody makes between the start and the release commit stops the
  release before its tag
- The release commit holds only the files the release writes, and what your
  hooks add. What somebody edits elsewhere meanwhile stays uncommitted. These
  stop the release: a change of one of these files until it is staged, a new
  commit before the first write, a link that leads one of them out of the
  repository, and a file that a link or `pyproject.toml` names and that git does
  not track. A change in the very moment in which the release writes the same
  file can get lost

---

## When a Step Fails

A release that stops leaves nothing behind, or its message names the command
that goes on. A printed git command contains its directory; for a pkgmgr command
the message says where to run it:

| What failed | What is left | How to go on |
| --- | --- | --- |
| Writing a file, the commit, the signature or the version tag | nothing | solve it, then the printed `pkgmgr release`, with your text in it |
| The push, because somebody else pushed the branch or the same version | nothing, as long as no server has yours | the same; it pulls first, and a branch without an upstream needs your merge |
| The push, for another reason | commit and tag, here | the printed `pkgmgr release --retry` |
| A mirror, and the branch has moved on since | a released version | the printed `git push`, then the printed `pkgmgr release --retry`; when the mirror has another tag of that name, the next version |
| Only `latest` | a finished release, exit code 0 | the printed git commands |
| The push, and you have committed since | commit and tag, here | the `git push` that `pkgmgr release --retry` prints |
| The upload | a released version | the printed `pkgmgr publish`, or `pkgmgr release --retry --close` where the branch is to be closed |
| Closing the branch | a released and published version | the printed `pkgmgr branch close`, or the `git push` that deletes the branch where only origin still has it |

Ctrl-C counts as a failure of the step it hits; the exit code is 130 then.

When somebody switches the branch or commits while a release runs, that is never
pushed, uploaded or closed with it: `--close` merges the released commit and no
later one. The printed `pkgmgr release --retry --close` names the tree of its
version, so it stops when another release is checked out by then.

Only what this run has made is taken back. When somebody has put work on top of
the release commit, or gave it a branch or tag, it stays, and the message names
the `git revert` that takes back only the version. A file that changed after the
release had written it, also through a hook, stays as it is, and so does what
somebody else has staged; the printed command asks for each part. A tag that a
server has, or could have, is never deleted. A killed process or a power cut
leaves what was made until then.

---

## Releasing Through a Pull Request (`--prepare`, `--finish`)

Where the main branch changes only through pull requests, a release takes two
steps and never pushes to main:

1. On the branch of the pull request, `pkgmgr release minor --prepare` writes
   the version and its changelog entry and stages them. Commit them together
   with the change. Nothing is committed, tagged or pushed for you.
2. After the merge, `pkgmgr release --finish` on the main branch pulls, puts
   the version tag on the commit that brought the newest entry of
   `CHANGELOG.md`, moves `latest` and publishes. Version and text come from that
   entry.

What to expect:

- `--prepare` stops before its first change when one of the files it writes has
  changes that are not staged, was deleted without staging that or is reached
  through a symbolic link, when `pyproject.toml` or `Cargo.toml` declares a
  version it cannot replace, or when the server has no tag for the newest
  version in `CHANGELOG.md` yet
- When the server has the version on a commit that main does not have, and whose
  files main never had, `--finish` stops before `latest`, the mirrors and the
  upload. It prints the command that compares the two, and the one with
  `--expect-tree` that accepts it
- `--finish` stops without a tag when the server has the version already, when
  your main is not the main of the server, or when `pyproject.toml` or a
  packaging file names another version. Correct that through a second pull
  request: the tag then marks the first commit whose files agree
- Where `docs/changelog/` exists, `--finish` stops without a tag when the entry
  does not have the form that goes with it. Correct that through a second pull
  request too
- When two pull requests each brought an entry, `--finish` names both versions
  and tags neither, also when they are the same. Join the entries under the
  higher version; the tag then marks the merge that did it. Two entries that are
  equal word for word become one in the merge, so give each a text of its own
- When main has moved on since the merge, the tag still marks the merge, and the
  package is built from the files of the tag. Your checkout stays as it is. Where
  the package goes stands in the `MIRRORS` file of the tagged commit. When that
  file cannot be used, or names another project than `pyproject.toml` there,
  `--finish` stops without a tag; correct that through a second pull request too.
  When the upload fails, the output names the commands that repeat it
- A later pull request that changes the text of the entry moves the tag to its
  own merge, with everything that was merged in between
- When GitHub rebases a pull request, its commits reach main one by one, and the
  tag marks the one with the version. Write the version last, or name the tree
  you tested with `--expect-tree`: then the commit with that tree gets the tag
- When main went on while the release was tested on a branch of its own, no
  commit of main has the tested tree. With `--expect-tree` the tag then marks the
  tip of the merged branch. That needs a merge commit, and only the tip counts,
  not a commit in the middle of the branch
- After a failed push, run `--finish` again: it sends the same tag, also to a
  mirror that failed, moves `latest` and publishes. When only `latest` cannot
  be moved, the release is done, and the output names the two commands that do
  it; they are for as long as no newer version is out
- A release goes to `origin`. Where main follows a remote of another name, as in
  a fork, `--finish` stops; release in a clone of the repository itself
- When `.github/repository.yml` closes the main branch for everybody, the
  one-step release, `--close` and `pkgmgr branch close` stop there before they
  change anything. Where it exempts somebody, the server decides
- When a ruleset on GitHub takes changes of the branch only through a pull
  request and you may not bypass it, the one-step release stops there too
- When only the server refuses main, the one-step release leaves its commit and
  tag in your checkout and prints the commands that bring them through a pull
  request

---

## Semantic Versioning

The next version follows the highest one among the tags of the server and those
on the commits of the current branch. Tags that came along with other commits do
not count. A version whose tag is in the checkout already is left out. When the
version is another one than the preview has shown, the release stops.

- Tags must follow the format `vX.Y.Z`
- The release type controls the version bump:
  - `patch`
  - `minor`
  - `major`

The new tag is always created as an **annotated tag**.

---

## Floating `latest` Tag

The floating `latest` tag is handled explicitly:

- `latest` is updated **only if** the server has no higher version
- Versions are compared as semantic versions
- `latest` always points to the commit behind the version tag
- Updating `latest` uses a forced push by design

This guarantees that `latest` always represents the highest released version,
never an older release.

---

## Preview Mode

Preview mode (`--preview`) performs a full dry-run:

- No files are modified
- No Git commands are executed
- All intended actions are printed

Example preview output includes:

- version bump
- file updates
- commit message
- tag creation
- branch and tag pushes
- `latest` update (if applicable)

---

## Interactive vs Forced Mode

### Interactive (default)

1. Run a preview
2. Ask for confirmation
3. Execute the real release

### Forced (`--force`)

- Skips preview and confirmation
- Answers the question of `--close` with yes
- Executes the release immediately

---

## Branch Closing (`--close`)

When `--close` is enabled:

- `main` and `master` are **never** deleted
- Every other branch is merged into the main branch and deleted here and on
  `origin`, after one question (`y/N`) that `--force` answers with yes
- It happens after the release is published, because the merge moves `HEAD`
  away from the version tag
- After a failed push or upload the branch stays; `--retry --close` finishes the
  release and closes it, with the same question
- Without a yes, without a terminal, or when closing fails, the release stays
  done, the branch stays, and the exit code is 1

---

## Audited Tree (`--expect-tree <sha>`)

Pins the release to an audited tree:

- After the pull (`fetch` + `pull --ff-only`) and before any file is written,
  `git rev-parse HEAD^{tree}` must equal the given full sha
- Any other tree, also one a push brought in after the audit, aborts the
  release with a non-zero exit before any release file is written; the
  pull already ran and is not reverted, so HEAD and tracked files may
  have moved
- A release input (pyproject, changelogs, flake, packaging or Cargo
  files) that exists but is untracked is not part of the audited tree,
  so it aborts the release the same way
- With `--retry` the check runs before anything is pushed
- With `--finish` it is the tree of the commit that gets the tag

---

## Execution Flow (ASCII Diagram)

```text

+---------------------+
| pkgmgr release      |
+----------+----------+
|
v
+---------------------+
| Detect branch       |
+----------+----------+
|
v
+------------------------------+
| git fetch / pull --ff-only   |
+----------+-------------------+
|
v
+------------------------------+
| Determine next version       |
+----------+-------------------+
|
v
+------------------------------+
| Update versioned files       |
+----------+-------------------+
|
v
+------------------------------+
| Commit release               |
+----------+-------------------+
|
v
+------------------------------+
| Create version tag (vX.Y.Z)  |
+----------+-------------------+
|
v
+------------------------------+
| Push branch + version tag    |
+----------+-------------------+
|
v
+---------------------------------------+
| Is this the highest version?           |
+----------+----------------------------+
|
yes  |  no
|
v
+------------------------------+        +----------------------+
| Update & push `latest` tag   |        | Skip `latest` update |
+----------+-------------------+        +----------------------+
|
v
+------------------------------+
| Close branch (optional)      |
+------------------------------+

```

---

## Design Goals

- Deterministic and reproducible releases
- No implicit Git side effects
- Explicit tag handling
- Safe defaults for interactive usage
- Automation-friendly forced mode
- Clear separation of concerns:
  - `workflow.py`: orchestration
  - `finish.py`: the release of a merged version
  - `checks/`: what has to be right before a version gets its tag
  - `push/`: the push, `--retry`, and the way on after a refusal
  - `undo/`: takes back what a failed run has made
  - `closing.py`: `--close`
  - `files/`: the text of each file
  - `../changelog/`: `docs/changelog/`. `entries.py` reads the releases,
    `refusals.py` names what would get lost, `older.py` moves them, `tracked.py`
    asks git, `form.py` checks a text
  - `git_ops.py`: Git operations
  - `prompts.py`: user interaction
  - `versioning.py`: SemVer logic

---

## Summary

`pkgmgr release` is a **deliberately strict** release mechanism.

It trades convenience for safety, traceability, and correctness, which makes it
suitable for both interactive development workflows and fully automated CI/CD
