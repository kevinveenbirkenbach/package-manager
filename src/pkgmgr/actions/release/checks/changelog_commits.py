from __future__ import annotations

import re

from pkgmgr.core.git import run
from pkgmgr.core.version.semver import SemVer

from ..files import newest_entry
from ..git_ops import git_here
from ..versioning import text_at

LAST_CHANGE = (
    "log",
    "-1",
    "--no-show-signature",
    "--no-textconv",
    "--first-parent",
    "--diff-merges=first-parent",
    "--no-patch",
    "--format=%H",
)


def _has_entry(commit: str, entry: tuple[SemVer, str], changelog_path: str) -> bool:
    try:
        return newest_entry(text_at(commit, changelog_path)) == entry
    except RuntimeError:
        return False


def commits_since(entry: tuple[SemVer, str], changelog_path: str) -> list[str]:
    """
    Args:
        entry: the version and the text of the newest changelog entry.
        changelog_path: that changelog.

    Returns:
        The commits of the main branch that have the entry as it is now. The first
        is the merge that brought its heading, or a later one that changed its text.

    Raises:
        RuntimeError: the history here does not show it.
    """
    version = entry[0]
    if run(["rev-parse", "--is-shallow-repository"]) == "true":
        raise RuntimeError(
            "This clone has only a part of the history, so it does not show which "
            f"commit brought version {version}. Fetch all of it with "
            f"'{git_here()} fetch --unshallow'."
        )
    heading = rf"^##[[:space:]]+\[v?{re.escape(str(version))}\]"
    first = run([*LAST_CHANGE, "--pickaxe-regex", f"-S{heading}", "--", changelog_path])
    if not first:
        raise RuntimeError(f"No commit here brought the heading of version {version}.")
    later = run(["rev-list", "--first-parent", "--reverse", f"{first}..HEAD"])
    commits = [
        commit
        for commit in [first, *later.split()]
        if _has_entry(commit, entry, changelog_path)
    ]
    if first not in commits:
        print(
            f"[INFO] The entry of version {version} was changed after commit "
            f"{first[:10]} brought it, so that commit does not get the tag."
        )
    return commits


def merged_tips(
    commits: list[str], entry: tuple[SemVer, str], changelog_path: str
) -> dict[str, str]:
    """
    Args:
        commits: commits of the main branch.
        entry: the version and the text of the newest changelog entry.
        changelog_path: that changelog.

    Returns:
        The tips of the branches that these commits merged, as far as they have
        the entry as it is now, each with the state of main before its merge.
    """
    if not commits:
        return {}
    listed = run(["rev-list", "--no-walk=unsorted", "--parents", *commits])
    merges = [line.split()[1:] for line in listed.splitlines()]
    return {
        tip: before
        for before, *tips in filter(None, merges)
        for tip in tips
        if _has_entry(tip, entry, changelog_path)
    }
