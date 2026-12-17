from __future__ import annotations

import contextlib
import os

MARKER = ".pkgmgr-create"


def _path(repo_dir: str) -> str:
    return os.path.join(repo_dir, MARKER)


def unfinished(repo_dir: str) -> bool:
    """
    Args:
        repo_dir: the create target.

    Returns:
        True when repo_dir holds the marker of a create that has not finished.
    """
    marker = _path(repo_dir)
    return os.path.isfile(marker) and not os.path.islink(marker)


def begin(repo_dir: str) -> None:
    """
    Args:
        repo_dir: the create target; created with the marker inside.
    """
    os.makedirs(repo_dir, exist_ok=True)
    with open(_path(repo_dir), "a", encoding="utf-8"):
        pass


def finish(repo_dir: str) -> None:
    """
    Args:
        repo_dir: the create target whose marker is removed.
    """
    with contextlib.suppress(FileNotFoundError):
        os.remove(_path(repo_dir))
