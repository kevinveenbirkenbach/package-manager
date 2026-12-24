from __future__ import annotations

import os
import shlex
from fnmatch import fnmatchcase

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.commands import (
    fetch,
    ff_to_upstream,
    push,
    tag_force_annotated,
)
from pkgmgr.core.git.queries import (
    get_repo_root,
    get_tags,
    get_upstream_remote,
    list_remotes,
)
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import SemVer, find_latest_version

MAIN_BRANCHES = ("main", "master")


def release_subject(version: str) -> str:
    return f"Release version {version}"


def ensure_clean_and_synced(*, preview: bool = False) -> None:
    """
    Raises:
      RuntimeError: a tracked file is modified, so what was tested here is not
        what the release would ship.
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
            fetch(remote="origin", tags=True, force=True, preview=preview)
        return

    print("[INFO] Syncing with remote before making any changes...")

    fetch(remote="origin", prune=True, tags=True, force=True, preview=preview)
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
    listed = run(["ls-remote", "--", address, *patterns])
    pairs = (line.partition("\t") for line in listed.split("\n") if line)
    found = {ref.removesuffix("^{}"): commit for commit, _, ref in pairs}
    # Exception: ls-remote also lists each longer name that ends like a pattern.
    return {
        ref: commit
        for ref, commit in found.items()
        if any(fnmatchcase(ref, pattern) for pattern in patterns)
    }


def released_tags() -> list[str]:
    """
    Returns:
      The tags of the server; those of the checkout when it has no origin.
    """
    if "origin" not in list_remotes():
        return get_tags()
    listed = server_refs("origin", "refs/tags/*")
    return [ref.removeprefix("refs/tags/") for ref in listed]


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


def unstage(files: list[str]) -> None:
    names = pathspecs(files)
    # Exception: the question works while another git process locks the index.
    if names and run(["diff", "--cached", "--name-only", "--", *names]):
        run(["reset", "--quiet", "--", *names])


def listed_files(*listing: str) -> list[str]:
    """
    Args:
      listing: a git command that prints one path per line.

    Returns:
      Those paths, without the ones that are no UTF-8.
    """
    names = []
    # Exception: a name that is no UTF-8 stops the command unless git quotes it.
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


def ensure_writable(files: list[str]) -> None:
    """
    Args:
      files: files the release reads and writes, also missing ones.

    Raises:
      RuntimeError: one of them is closed for this user; found out only when its
        turn comes, it would leave the files before it changed.
    """
    closed = [
        name
        for name in files
        if os.path.exists(name) and not os.access(name, os.R_OK | os.W_OK)
    ]
    if closed:
        raise RuntimeError(
            "The version is written into these files, and this user may not read and "
            "write them:\n" + "\n".join(closed)
        )


def ensure_no_links(files: list[str]) -> None:
    """
    Args:
      files: files a prepared release writes and stages, also missing ones.

    Raises:
      RuntimeError: one of them is a symbolic link or lies behind one; git would
        not stage the version in the file it leads to.
    """
    links = [name for name in files if os.path.realpath(name) != os.path.abspath(name)]
    if links:
        raise RuntimeError(
            "A pull request can bring the version only in files, and symbolic links "
            f"lead to these: {', '.join(links)}. Put the files themselves there, then "
            "repeat."
        )


def leading_out(files: list[str]) -> list[str]:
    """
    Returns:
      Those of the files that a symbolic link leads out of the repository.
    """
    if all(os.path.realpath(name) == os.path.abspath(name) for name in files):
        return []
    root = os.path.realpath(get_repo_root() or os.getcwd())
    return [
        name
        for name in files
        if os.path.commonpath([root, os.path.realpath(name)]) != root
    ]


def ensure_inside(files: list[str]) -> None:
    """
    Raises:
      RuntimeError: a symbolic link leads a file the release writes out of the
        repository.
    """
    outside = leading_out(files)
    if outside:
        raise RuntimeError(
            "A symbolic link leads out of the repository, so the release would "
            f"change a file there: {', '.join(map(visible, outside))}. Put the file "
            "itself in its place."
        )


def behind_links(files: list[str]) -> list[str]:
    """
    Args:
      files: files the release has written.

    Returns:
      Each once, as the file that git tracks: behind a symbolic link the one it
      leads to.
    """
    found = dict.fromkeys(os.path.realpath(name) for name in files)
    return [os.path.relpath(name) for name in found]


def without_ignored(files: list[str]) -> list[str]:
    """
    Args:
      files: files the release has written.

    Returns:
      Those that git may stage; the Cargo.lock of a library is often ignored.
    """
    listing = ["ls-files", "--others", "--ignored", "--exclude-standard", "--", *files]
    ignored = run(listing).splitlines() if files else []
    return [name for name in files if os.path.relpath(name) not in ignored]


def update_latest_tag(new_tag: str, *, preview: bool = False) -> None:
    """
    Move the floating 'latest' tag to the newly created release tag.

    Notes:
    - We dereference the tag object via `<tag>^{}` so that 'latest' points to the commit.
    - 'latest' is forced (floating tag), therefore the push uses --force.
    """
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


def _is_highest(tag: str) -> bool:
    newest = find_latest_version(
        ref.removeprefix("refs/tags/") for ref in server_refs("origin", "refs/tags/*")
    )
    return newest is None or newest[1] <= SemVer.parse(tag)


def move_latest(tag: str, *, preview: bool) -> None:
    """
    Args:
        tag: the version tag that was just released; `latest` stays where it is
            when the server has a higher one.
        preview: only print the commands.
    """
    try:
        if _is_highest(tag):
            update_latest_tag(tag, preview=preview)
        else:
            print(f"[INFO] Skipping 'latest' update (tag {tag} is not the highest).")
    except GitRunError as exc:
        print(f"[WARN] Failed to update floating 'latest' tag for {tag}: {exc}")
        print(
            "The release itself is done. Once that is solved, and while no newer "
            "version is out, move the tag with:\n"
            f"  {git_here()} tag -f -a -m latest latest '{tag}^{{}}' &&\n"
            f"  {git_here()} push --force origin refs/tags/latest"
        )
