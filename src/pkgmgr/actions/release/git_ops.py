from __future__ import annotations

import os
import shlex
from fnmatch import fnmatchcase

from pkgmgr.actions.repository._trusted import push_remote, try_git
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.commands import (
    fetch,
    ff_to_upstream,
    push,
    tag_force_annotated,
)
from pkgmgr.core.git.queries import (
    get_upstream_remote,
    list_remotes,
)
from pkgmgr.core.git.urls import redact_urls
from pkgmgr.core.text import visible

MAIN_BRANCHES = ("main", "master")


def release_subject(version: str) -> str:
    return f"Release version {version}"


def _lines(place: str, *listing: str) -> list[str]:
    """
    Args:
      place: where the names are, for the message.
      listing: a git command that prints one branch or tag per line.

    Returns:
      Those lines.

    Raises:
      GitRunError: git failed, or one of the names is no UTF-8.
    """
    try:
        return [line for line in run([*listing]).split("\n") if line]
    except UnicodeDecodeError as exc:
        raise GitRunError(
            f"A tag of {place} has a name that is no UTF-8, so its versions cannot be "
            "read. Give that tag another name."
        ) from exc


def local_tags() -> dict[str, tuple[str, str]]:
    """
    Returns:
      Each tag of the checkout with its object and the commit it marks.
    """
    form = "--format=%(objectname)%09%(*objectname)%09%(refname)"
    lines = _lines("this checkout", "for-each-ref", form, "refs/tags")
    fields = (line.split("\t") for line in lines)
    return {
        ref.removeprefix("refs/tags/"): (own, peeled or own)
        for own, peeled, ref in fields
    }


def own_tags() -> list[str]:
    """
    Returns:
      The tags on the commits of this branch itself, without those on a commit that
      came with a merge.
    """
    commits = {*(try_git(".", "rev-list", "--first-parent", "HEAD") or "").split()}
    return [name for name, (_, commit) in local_tags().items() if commit in commits]


def _is_held(commit: str, losing: set[str]) -> bool:
    """
    Returns:
      Whether a branch has the commit, or a tag that is not one of the losing ones.
    """
    listing = ("for-each-ref", "--format=%(refname)", "--contains", commit)
    try:
        return bool({*_lines("this checkout", *listing)} - losing)
    except GitRunError:
        return False


def _keeping(name: str) -> str:
    if not can_name(name):
        return visible(name)
    kept, tag = shlex.quote(f"kept-{name}"), shlex.quote(name)
    return (
        f"{git_here()} tag {kept} {shlex.quote(f'refs/tags/{name}')} && "
        f"{git_here()} tag -d {tag}"
    )


def _refuse_lost(here: dict[str, tuple[str, str]], moved: list[str]) -> None:
    """
    Args:
      here: the tags of this checkout, as local_tags returns them.
      moved: the names that are another tag on the server.

    Raises:
      RuntimeError: only one of these tags still has its commits here.
    """
    losing = {f"refs/tags/{name}" for name in moved}
    named = (name for name in moved if name != "latest")
    lost = [name for name in named if not _is_held(here[name][1], losing)]
    if lost:
        raise RuntimeError(
            "The server has other tags of these names, and no branch has the commits "
            "of the ones here. This keeps them under another name, then repeat:\n  "
            + "\n  ".join(map(_keeping, lost))
        )


def _sync_tags() -> None:
    """
    Raises:
      RuntimeError: the server has another tag of the same name than this checkout,
        and only that one still has its commits here; no tag has changed.
    """
    here = local_tags()
    listed = _lines("origin", "ls-remote", "--refs", "--tags", "--", "origin")
    pairs = (line.partition("\t") for line in listed)
    there = {ref.removeprefix("refs/tags/"): own for own, _, ref in pairs}
    moved = sorted(name for name in here.keys() & there if here[name][0] != there[name])
    if not moved and there.keys() <= here.keys():
        return
    _refuse_lost(here, moved)
    for name in moved:
        if name != "latest":
            print(
                f"[INFO] The server has another tag {visible(name)}, which replaces "
                f"the one here. That was {here[name][0]}."
            )
    forced = tuple(f"+refs/tags/{name}:refs/tags/{name}" for name in moved)
    fetch(remote="origin", tags=True, refspecs=forced)


def fetch_origin(*, prune: bool, preview: bool) -> None:
    """
    Args:
      prune: forget the branches that origin has no more.
      preview: only print the commands.

    Raises:
      RuntimeError: as _sync_tags raises it.
    """
    fetch(remote="origin", prune=prune, preview=preview)
    if preview:
        fetch(remote="origin", tags=True, preview=True)
    else:
        _sync_tags()


def ensure_clean_and_synced(*, preview: bool = False) -> None:
    """
    Raises:
      RuntimeError: a tracked file is modified, so what was tested here is not
        what the release would ship; or as _sync_tags raises it.
    """
    dirty = run(["status", "--porcelain", "--untracked-files=no"])
    if dirty:
        raise RuntimeError(
            "Tracked changes in the release checkout; commit or park them "
            f"first, the release would go out without them:\n{dirty}"
        )

    remote = get_upstream_remote(cwd=".")
    if not remote:
        print("[INFO] No upstream configured for current branch. Skipping pull.")
        if "origin" in list_remotes():
            fetch_origin(prune=False, preview=preview)
        return

    print("[INFO] Syncing with remote before making any changes...")

    fetch_origin(prune=True, preview=preview)
    if remote != "origin":
        fetch(remote=remote, preview=preview)
    ff_to_upstream(cwd=".", preview=preview)


def server_refs(address: str, *patterns: str) -> dict[str, str]:
    """
    Args:
      address: the server, or the remote that names it.
      patterns: the refs to ask for.

    Returns:
      Each of them that is there with its commit, also behind an annotated tag.
    """
    place = redact_urls(visible(address))
    listed = _lines(place, "ls-remote", "--", address, *patterns)
    pairs = (line.partition("\t") for line in listed)
    found = {ref.removesuffix("^{}"): commit for commit, _, ref in pairs}
    return {
        ref: commit
        for ref, commit in found.items()
        if any(fnmatchcase(ref, pattern) for pattern in patterns)
    }


def released_tags(*others: str) -> list[str]:
    """
    Args:
      others: further remotes that count.

    Returns:
      The tags of origin and of these; those of the checkout when it has no origin.
    """
    remotes = list_remotes()
    if "origin" not in remotes:
        return [*local_tags()]
    asked = {"origin", *others} & {*remotes}
    listed = (server_refs(remote, "refs/tags/*") for remote in sorted(asked))
    return [ref.removeprefix("refs/tags/") for refs in listed for ref in refs]


def counted_tags(branch: str, *, preview: bool) -> list[str]:
    """
    Args:
      branch: the branch that is released.
      preview: count what is here when a server does not answer.

    Returns:
      The tags after which the next version comes: those of origin and of the remote
      the branch goes to, and those on the commits of the branch itself.
    """
    try:
        return [*released_tags(push_remote(".", branch)), *own_tags()]
    except GitRunError:
        if not preview:
            raise
        print("[INFO] The server names no tags, so this counts the ones here.")
        return [*local_tags()]


def here() -> str:
    return visible(os.getcwd())


def git_here() -> str:
    """
    Returns:
      The start of a git command for the terminal that works in this checkout,
      wherever the user is.
    """
    return f"git -C {shlex.quote(os.getcwd())}"


def can_name(name: str) -> bool:
    """
    Args:
      name: a branch or a remote.

    Returns:
      Whether a printed command can name it: it is no option there and prints as
      it is.
    """
    return not name.startswith("-") and visible(name) == name


def refuse_odd_name(branch: str) -> None:
    """
    Raises:
      RuntimeError: the commands that a stopped release prints cannot name the
        branch.
    """
    if not can_name(branch):
        raise RuntimeError(
            f"No command can name the branch {visible(branch)}. Give it another "
            f"name first with:\n  {git_here()} branch -m <name>"
        )


def tagging(tag: str) -> str:
    """
    Returns:
      The commands that give a version which was released without one its tag.
    """
    return f"'{git_here()} tag -a {tag} <commit>' and '{git_here()} push origin {tag}'"


def pathspecs(files: list[str]) -> list[str]:
    """
    Args:
      files: names of files.

    Returns:
      What git takes for exactly these, also when it would read one as a pattern
      or an option.
    """
    return [
        f":(literal){name}" if set(name) & set("*?[\\") or name[0] in "-:" else name
        for name in files
    ]


def files_of(commit: str) -> list[str]:
    listing = ("diff-tree", "-r", "--root", "--no-commit-id", "--name-only")
    return listed_files(*listing, "--relative", commit)


def listed_files(*listing: str) -> list[str]:
    """
    Args:
      listing: a git command that prints one path per line.

    Returns:
      Those paths, without the ones that are no UTF-8.
    """
    names = []
    for name in run(["-c", "core.quotePath=true", *listing]).splitlines():
        if name.startswith('"'):
            octets = name[1:-1].encode().decode("unicode_escape").encode("latin-1")
            try:
                name = octets.decode()
            except UnicodeDecodeError:
                continue
        names.append(name)
    return names


def ensure_tree(commit: str, expected: str | None) -> None:
    if expected is None:
        return
    actual = run(["rev-parse", f"{commit}^{{tree}}"])
    if actual != expected:
        raise RuntimeError(
            f"{commit} tree {actual} is not the expected tree {expected}; "
            "refusing to release an unaudited tree"
        )


def ensure_inputs_tracked(expected: str | None, files: list[str]) -> None:
    """
    Args:
      expected: the audited tree sha, or None to skip the check.
      files: files the release writes or stages.

    Raises:
      RuntimeError: one of the files is not tracked, so its content is
        not part of the audited tree.
    """
    if expected is None or not files:
        return
    untracked = run(["ls-files", "--others", "--", *pathspecs(files)])
    if untracked:
        raise RuntimeError(
            f"Release inputs not in the audited tree {expected}:\n{untracked}\n"
            "refusing to release unaudited content"
        )


def ensure_no_edits(files: list[str]) -> None:
    """
    Args:
      files: files the release reads or writes, also missing ones.

    Raises:
      RuntimeError: one of them has changes that are not staged or was deleted;
        that would be staged with the version, or it is left from a try that
        failed.
    """
    names = pathspecs(files)
    edited = run(["diff", "--name-only", "--", *names]) if names else ""
    if edited:
        raise RuntimeError(
            "The release reads or writes these files, and they have changes that are "
            f"not staged:\n{edited}\nStage those changes or take them back, then "
            "repeat."
        )


def update_latest_tag(new_tag: str, *, preview: bool = False) -> None:
    target_ref = f"{new_tag}^{{}}"
    print(
        f"[INFO] Updating 'latest' tag to point at {new_tag} (commit {target_ref})..."
    )

    tag_force_annotated(
        name="latest",
        target=target_ref,
        message=f"Floating latest tag for {new_tag}",
        preview=preview,
    )
    push("origin", "latest", force=True, preview=preview)
