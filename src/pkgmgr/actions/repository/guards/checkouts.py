from __future__ import annotations

import os

from pkgmgr.actions.branch.held import _common_dir
from pkgmgr.actions.branch.sweep.changes import _head
from pkgmgr.actions.branch.sweep.model import Worktree
from pkgmgr.actions.branch.sweep.probes import _inside
from pkgmgr.actions.branch.sweep.worktrees import (
    _own_git_dir,
    _pointer,
    _toplevel,
    _worktrees,
)
from pkgmgr.actions.repository.guards.damage import missing, vet
from pkgmgr.core.git.queries.hazards import _config_values, _path_on_this_host

REMOTE, REWRITTEN = ("remote.", ".url"), ("url.", ".insteadof")
URLS = r"^(remote\..*\.url|url\..*\.insteadof)$"


def _named(
    found: list[tuple[str, str]], around: tuple[str, str]
) -> list[tuple[str, str]]:
    start, end = around
    return [
        (key[len(start) : -len(end)], value)
        for key, value in found
        if key.startswith(start) and key.endswith(end)
    ]


def _address(directory: str, url: str, rules: list[tuple[str, str]]) -> str | None:
    """
    Args:
        directory: absolute path of a checkout.
        url: the address of a remote as the config has it.
        rules: what git puts in place of the start of an address, and that start.

    Returns:
        The folder on this computer that it is, None for a server.
    """
    fits = [(len(old), new) for new, old in rules if url.startswith(old)]
    size, new = max(fits, default=(0, ""))
    path = _path_on_this_host(new + url[size:])
    if path is None:
        return None
    return os.path.realpath(os.path.join(directory, os.path.expanduser(path)))


def servers(directory: str) -> list[str]:
    """
    Args:
        directory: absolute path of a checkout.

    Returns:
        For git, an argument per remote of it whose branches count as saved. A
        remote that lies in the repository itself goes with it and is left out.

    Raises:
        GitBaseError: when git cannot list them.
    """
    common = os.path.realpath(_common_dir(directory))
    folder = os.path.dirname(common) if common.endswith("/.git") else common
    homes = [os.path.realpath(directory), common, folder]
    found = _config_values(directory, URLS)
    rules = _named(found, REWRITTEN)
    remotes = {name: True for name, _ in _named(found, REMOTE)}
    for name, url in _named(found, REMOTE):
        place = _address(directory, url, rules)
        if place and any(_inside(place, home) for home in homes):
            remotes[name] = False
    return [f"--remotes={name}" for name, apart in remotes.items() if apart]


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


def same_place(directory: str, tree: Worktree) -> bool:
    """
    Args:
        directory: absolute path of a checkout.
        tree: a checkout that git lists.

    Returns:
        Whether git lists it in that folder.
    """
    here = os.path.realpath(directory)
    return os.path.isabs(tree.path) and os.path.realpath(tree.path) == here


def _own_entries(
    directory: str, there: list[Worktree], common: str, git_dir: str
) -> list[Worktree]:
    """
    Args:
        directory: absolute path of a working copy.
        there: the checkouts that git lists in that folder.
        common: the git directory that they share.
        git_dir: the git directory of directory itself.

    Returns:
        Those that can be directory itself, the likeliest first.
    """
    if git_dir == common:
        return [tree for tree in there if tree.main]
    recorded = _pointer(os.path.join(git_dir, "gitdir"), git_dir)
    place = os.path.join(os.path.realpath(directory), ".git")
    if recorded is None or os.path.realpath(recorded) != place:
        return []
    head = _head(directory)
    linked = (tree for tree in there if not tree.main)
    return sorted(linked, key=lambda tree: tree.head != head)


def _apart(
    directory: str, trees: list[Worktree], common: str, git_dir: str
) -> list[Worktree]:
    """
    Args:
        directory: absolute path of a working copy.
        trees: the checkouts that git lists for its repository.
        common: the git directory that they share.
        git_dir: the git directory of directory itself.

    Returns:
        All but the entry of directory itself. Another one can name the same
        folder, when its own was moved or removed and this one took the place.
    """
    there = [tree for tree in trees if same_place(directory, tree)]
    mine = _own_entries(directory, there, common, git_dir)[:1]
    return [tree for tree in trees if not any(tree is own for own in mine)]


def other_checkouts(directory: str) -> list[Worktree]:
    """
    Args:
        directory: absolute path of a working copy.

    Returns:
        Every other checkout that git lists for its repository.

    Raises:
        GitBaseError: when git cannot list them.
    """
    return _apart(directory, _worktrees(directory), *_own_git_dir(directory))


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
    listed = _with_files(_worktrees(directory), common)
    trees = _apart(directory, listed, common, git_dir)
    return [t for t in trees if t.path and not _is_itself(t, common, git_dir)]
