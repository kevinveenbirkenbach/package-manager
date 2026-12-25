from __future__ import annotations

from ..run import run


def list_tags(pattern: str = "*", *, cwd: str = ".") -> list[str]:
    """
    Args:
        pattern: what the names have to match, as `git tag --list` reads it.
        cwd: the repository to read.

    Returns:
        The tags of that kind, each name as it is.
    """
    found = run(["tag", "--list", pattern], cwd=cwd)
    return [name for name in found.split("\n") if name]
