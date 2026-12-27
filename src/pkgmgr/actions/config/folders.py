from __future__ import annotations

import os

from pkgmgr.actions.branch.sweep.worktrees import _own_git_dir, _toplevel
from pkgmgr.actions.repository.create.model import RepoParts
from pkgmgr.actions.repository.create.parser import parse_identifier
from pkgmgr.core.git.errors import GitBaseError, GitNotRepositoryError
from pkgmgr.core.git.queries import get_config_values
from pkgmgr.core.git.run import strict_env
from pkgmgr.core.git.urls import is_address
from pkgmgr.core.text import visible


def short(path: str) -> str:
    """
    Args:
        path: an absolute path.

    Returns:
        It for the terminal, with ~ for the home directory.
    """
    home = os.path.expanduser("~")
    return visible(f"~{path[len(home) :]}" if path.startswith(home + os.sep) else path)


def _origin(folder: str) -> str:
    """
    Args:
        folder: absolute path of a folder.

    Returns:
        The address of its remote `origin` as its git config has it, "" without
        one.

    Raises:
        ValueError: it is not the main working copy of a repository. The text
            goes on after its name.
    """
    try:
        top = _toplevel(folder)
        common, git_dir = _own_git_dir(folder)
        origin = get_config_values("remote.origin.url", cwd=folder)
    except GitNotRepositoryError:
        raise ValueError("is no git repository") from None
    except (GitBaseError, OSError, UnicodeDecodeError):
        raise ValueError(
            "cannot be read by git; `git status` there names the reason"
        ) from None
    if not top:
        raise ValueError("is a git repository without a working copy")
    if os.path.realpath(top) != os.path.realpath(folder):
        raise ValueError(f"lies inside the repository {short(top)}")
    if git_dir != common:
        raise ValueError("is a linked worktree of another working copy")
    return origin[0] if origin else ""


def folder_parts(folder: str) -> RepoParts:
    """
    Args:
        folder: absolute path of something on this computer, which may come from
            a stranger. No program that its git config names is started.

    Returns:
        The repository that the address of its remote `origin` names.

    Raises:
        ValueError: it is no working copy with such an address. The text goes on
            after its name and repeats nothing of the address.
    """
    if not os.path.isdir(folder):
        raise ValueError("is no folder")
    if not folder.isprintable():
        raise ValueError("has a control character in its path")
    with strict_env():
        origin = _origin(folder)
    if not origin:
        raise ValueError("has no remote origin")
    if not is_address(origin):
        raise ValueError("has an origin that is neither an https nor a git@ address")
    try:
        return parse_identifier(origin)
    except ValueError as error:
        raise ValueError(f"has an origin that is refused: {error}") from None
