from __future__ import annotations

import os

WORKTREE_DEPTH = 6


def _owner_root(checkout: str) -> str | None:
    try:
        with open(os.path.join(checkout, ".git"), encoding="utf-8") as fh:
            gitdir = fh.read().strip().removeprefix("gitdir: ")
    except OSError:
        return None
    parent = os.path.dirname(os.path.realpath(os.path.join(checkout, gitdir)))
    if os.path.basename(parent) != "worktrees":
        return None
    common = os.path.dirname(parent)
    return os.path.dirname(common) if os.path.basename(common) == ".git" else common


def shared_owners(worktrees_root: str) -> list[str]:
    """
    Args:
        worktrees_root: the folder that holds the worktrees of many repositories.

    Returns:
        The main worktree of each repository that has one in there.
    """
    owners: set[str] = set()
    base = worktrees_root.rstrip("/").count("/")
    for path, dirs, files in os.walk(worktrees_root):
        dirs.sort()
        owner = _owner_root(path) if ".git" in files else None
        if owner:
            owners.add(owner)
        if (
            ".git" in files
            or ".git" in dirs
            or path.count("/") - base >= WORKTREE_DEPTH
        ):
            dirs.clear()
    return sorted(owners)
