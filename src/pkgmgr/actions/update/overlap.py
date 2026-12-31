from __future__ import annotations

import os
from typing import Any

from pkgmgr.actions.branch.held import _common_dir
from pkgmgr.core.command.ink import REPO_KEYS
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier


def _folders(repo: dict[str, Any], repositories_base_dir: str) -> list[str]:
    """
    Returns:
        The real paths of the checkout and of a git folder outside of it, which
        a linked worktree and a folder inside a checkout share with others.
        Nothing when the entry names no usable path; its update says so and
        writes nothing.
    """
    named = repositories_base_dir and all(map(repo.get, REPO_KEYS))
    if not repo.get("directory") and not named:
        return []
    try:
        folder = os.path.realpath(resolve_repo_dir(repositories_base_dir, repo))
    except (OSError, ValueError):
        return []
    own = os.path.join(folder, ".git")
    is_own = os.path.isdir(own) and not os.path.islink(own)
    if is_own or not os.path.isdir(folder):
        return [folder]
    try:
        return [folder, os.path.realpath(_common_dir(folder))]
    except GitBaseError:
        return [folder]


def _names(repo: dict[str, Any], all_repos: list[dict[str, Any]]) -> set[str]:
    """
    Returns:
        What its virtual environment, its links and its program can be called.
    """
    identifier = get_repo_identifier(repo, all_repos)
    names = (identifier, repo.get("alias"), repo.get("repository"))
    return {str(name) for name in names if name}


def _touch(folders: list[str], others: list[str]) -> bool:
    """
    Returns:
        Whether a folder of the one is a folder of the other, or inside of it.
    """
    return any(
        os.path.commonpath([folder, other]) in (folder, other)
        for folder in folders
        for other in others
    )


def earlier_ones(
    repos: list[dict[str, Any]],
    repositories_base_dir: str,
    all_repos: list[dict[str, Any]],
) -> list[set[int]]:
    """
    Args:
        repos: the repositories to update.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository, for their names.

    Returns:
        For each repository the numbers of the earlier ones that write into the
        same folder: the same checkout, one inside the other, worktrees or
        folders of one repository, or a virtual environment or link of the same
        name.
    """
    folders = [_folders(repo, repositories_base_dir) for repo in repos]
    names = [_names(repo, all_repos) for repo in repos]
    return [
        {
            earlier
            for earlier in range(number)
            if names[earlier] & names[number]
            or _touch(folders[earlier], folders[number])
        }
        for number in range(len(repos))
    ]
