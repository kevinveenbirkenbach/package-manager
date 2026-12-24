from __future__ import annotations

import os

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.commands import (
    fetch,
    ff_to_upstream,
    push,
    tag_force_annotated,
)
from pkgmgr.core.git.queries import get_upstream_remote, list_tags
from pkgmgr.core.version.semver import SemVer, find_latest_version

MAIN_BRANCHES = ("main", "master")
LITERAL = "--literal-pathspecs"


def ensure_clean_and_synced(*, preview: bool = False) -> None:
    """
    Raises:
      RuntimeError: a tracked file is modified; the release commit uses
        ``commit -a`` and would ship it.
    """
    dirty = run(["status", "--porcelain", "--untracked-files=no"])
    if dirty:
        raise RuntimeError(
            "Tracked changes in the release checkout; commit or park them "
            f"first, the release commit would include them:\n{dirty}"
        )

    remote = get_upstream_remote(cwd=".")
    if not remote:
        print("[INFO] No upstream configured for current branch. Skipping pull.")
        return

    print("[INFO] Syncing with remote before making any changes...")

    fetch(remote="origin", prune=True, tags=True, force=True, preview=preview)
    if remote != "origin":
        fetch(remote=remote, preview=preview)
    ff_to_upstream(cwd=".", preview=preview)


def server_refs(*patterns: str) -> dict[str, str]:
    """
    Args:
      patterns: the refs to ask origin for.

    Returns:
      Each of them that is there with its commit, also behind an annotated tag.
    """
    listed = run(["ls-remote", "origin", *patterns])
    pairs = (line.partition("\t") for line in listed.split("\n") if line)
    return {ref.removesuffix("^{}"): commit for commit, _, ref in pairs}


def listed_files(*listing: str) -> list[str]:
    """
    Args:
      listing: a git command that prints one path per line.

    Returns:
      Those paths, without the ones that are no UTF-8.
    """
    names = []
    # Exception: a name that is no UTF-8 stops the command unless git quotes it.
    for name in run(["-c", "core.quotePath=true", *listing]).split("\n"):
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
    untracked = run([LITERAL, "ls-files", "--others", "--", *files])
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
    edited = run([LITERAL, "diff", "--name-only", "--", *files]) if files else ""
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


def _parse_v_tag(tag: str) -> tuple[int, ...] | None:
    """
    Parse tags like 'v1.2.3' into (1, 2, 3).
    Returns None if parsing is not possible.
    """
    if not tag.startswith("v"):
        return None

    raw = tag[1:]
    if not raw:
        return None

    parts = raw.split(".")
    out: list[int] = []
    for p in parts:
        if not p.isdigit():
            return None
        out.append(int(p))
    return tuple(out) if out else None


def is_highest_version_tag(tag: str) -> bool:
    """
    Return True if `tag` is the highest version among all tags matching v*.

    We avoid shelling out to `sort -V` and implement a small vX.Y.Z parser.
    Non-parseable v* tags are ignored for version comparison.
    """
    all_v = list_tags("v*")
    if not all_v:
        return True  # No tags yet -> current is highest by definition

    parsed_current = _parse_v_tag(tag)
    if parsed_current is None:
        # If the "current" tag isn't parseable, fall back to conservative behavior:
        # treat it as highest only if it matches the max lexicographically.
        latest_lex = max(all_v)
        print(f"[INFO] Latest tag (lex): {latest_lex}, Current tag: {tag}")
        return tag >= latest_lex

    parsed_all: list[tuple[int, ...]] = []
    for t in all_v:
        parsed = _parse_v_tag(t)
        if parsed is not None:
            parsed_all.append(parsed)

    if not parsed_all:
        # No parseable tags -> nothing to compare against
        return True

    latest = max(parsed_all)
    print(
        f"[INFO] Latest tag (parsed): v{'.'.join(map(str, latest))}, Current tag: {tag}"
    )
    return parsed_current >= latest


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


def _is_highest_on_server(tag: str) -> bool:
    newest = find_latest_version(
        ref.removeprefix("refs/tags/") for ref in server_refs("refs/tags/*")
    )
    return newest is None or newest[1] <= SemVer.parse(tag)


def move_latest(tag: str, *, by_server: bool, preview: bool) -> None:
    """
    Args:
        tag: the version tag that was just released; `latest` stays where it is
            when there is a higher one.
        by_server: compare with the tags of the server as they are now, not with
            those of the checkout.
        preview: only print the commands.
    """
    is_highest = _is_highest_on_server if by_server else is_highest_version_tag
    try:
        if is_highest(tag):
            update_latest_tag(tag, preview=preview)
        else:
            print(f"[INFO] Skipping 'latest' update (tag {tag} is not the highest).")
    except GitRunError as exc:
        print(f"[WARN] Failed to update floating 'latest' tag for {tag}: {exc}")
        print(
            "The release itself is done. Once that is solved, and while no newer "
            "version is out, move the tag with:\n"
            f"  git tag -f -a -m latest latest '{tag}^{{}}' &&\n"
            "  git push --force origin refs/tags/latest"
        )
