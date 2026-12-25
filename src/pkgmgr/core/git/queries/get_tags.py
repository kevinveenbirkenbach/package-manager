from __future__ import annotations

from ..run import run


def get_tags(cwd: str = ".") -> list[str]:
    """
    Args:
        cwd: the repository to read.

    Returns:
        All its tags, none when it has none.

    Raises:
        GitBaseError: it is no repository, or git could not read it.
    """
    return [name for name in run(["tag"], cwd=cwd).split("\n") if name]
