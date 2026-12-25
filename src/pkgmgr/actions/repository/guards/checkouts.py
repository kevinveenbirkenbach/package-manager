from __future__ import annotations

import os

from pkgmgr.actions.branch.sweep.model import Worktree
from pkgmgr.actions.branch.sweep.probes import _inside
from pkgmgr.actions.branch.sweep.worktrees import (
    _own_git_dir,
    _pointer,
    _toplevel,
    _worktrees,
)
from pkgmgr.actions.repository.guards.damage import missing, vet


def below(directory: str, places: list[str]) -> list[str]:
    """
    Args:
        directory: absolute path of a folder.
        places: folders of checkouts, as git lists them.

    Returns:
        Those that lie below directory, relative to it.
    """
    root = os.path.realpath(directory)
    return [
        os.path.relpath(os.path.realpath(place), root)
        for place in places
        if os.path.isabs(place)
        and os.path.isdir(place)
        and _inside(os.path.realpath(place), root)
    ]


def ways(directory: str, places: list[str]) -> list[str]:
    """
    Args:
        directory: absolute path of a checkout.
        places: folders of other checkouts, relative to it and below it.

    Returns:
        These folders and each folder that holds nothing but them, whose name
        tells nothing about a file in it.
    """
    found = set(places)
    for place in places:
        above = os.path.dirname(place)
        while above and all(
            f"{above}/{name}" in found
            for name in os.listdir(os.path.join(directory, above))
        ):
            found.add(above)
            above = os.path.dirname(above)
    return sorted(found)


def _apart(directory: str, trees: list[Worktree]) -> list[Worktree]:
    own = os.path.realpath(directory)
    return [
        tree
        for tree in trees
        if not os.path.isabs(tree.path) or os.path.realpath(tree.path) != own
    ]


def other_checkouts(directory: str) -> list[Worktree]:
    """
    Args:
        directory: absolute path of a working copy.

    Returns:
        Every other checkout that git lists for its repository.

    Raises:
        GitBaseError: when git cannot list them.
    """
    return _apart(directory, _worktrees(directory))


def _holds_no_files(bare: str, common: str, linked: list[str]) -> bool:
    """
    Args:
        bare: the folder that git lists for a bare repository.
        common: its git directory.
        linked: the folders of its linked worktrees.

    Returns:
        Whether nothing but the git directory and these worktrees is in it.
    """
    if os.path.realpath(bare) == common:
        return True
    return set(os.listdir(bare)) <= {".git", *ways(bare, below(bare, linked))}


def _is_itself(tree: Worktree, common: str, git_dir: str) -> bool:
    if tree.main:
        return git_dir == common
    if git_dir == common:
        return False
    recorded = _pointer(os.path.join(git_dir, "gitdir"), git_dir)
    return missing(tree.path) and recorded == os.path.join(tree.path, ".git")


def _with_files(trees: list[Worktree], common: str) -> list[Worktree]:
    main, linked = trees[0], trees[1:]
    if main.head is None:
        folders = [tree.path for tree in linked]
        return linked if _holds_no_files(main.path, common, folders) else trees
    return trees


def elsewhere(directory: str) -> list[Worktree]:
    """
    Args:
        directory: absolute path of a working copy.

    Returns:
        The other checkouts of its repository, none when directory is only a
        link or a folder in it. Git may list directory itself under another
        path: a main folder by its git directory when that lies apart, a linked
        one by the folder it was moved from. The folder of a bare repository is
        left out when it holds no files, and so is an entry without a folder,
        which the check for damage reports.

    Raises:
        GitBaseError: when git cannot tell, or as vet.
        OSError: when a folder cannot be read.
    """
    if os.path.islink(directory):
        return []
    top = _toplevel(directory)
    if top and os.path.realpath(top) != os.path.realpath(directory):
        return []
    common, git_dir = _own_git_dir(directory)
    vet(common)
    trees = _apart(directory, _with_files(_worktrees(directory), common))
    return [t for t in trees if t.path and not _is_itself(t, common, git_dir)]
