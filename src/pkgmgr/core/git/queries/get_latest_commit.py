from __future__ import annotations

from ..errors import GitBaseError
from ..run import run


def get_latest_commit(cwd: str = ".") -> str | None:
    """
    Args:
        cwd: a folder that somebody else may have written.

    Returns:
        The last commit there, None without one or when git cannot read it.
    """
    try:
        return run(["log", "-1", "--format=%H"], cwd=cwd, scan=True) or None
    except GitBaseError:
        return None
