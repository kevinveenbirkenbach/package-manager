from __future__ import annotations

from ..errors import GitBaseError
from ..run import run


def get_upstream_ref(*, cwd: str = ".") -> str | None:
    """
    Return the configured upstream ref for the current branch, or None if none.

    Equivalent to:
      git rev-parse --abbrev-ref --symbolic-full-name @{u}
    """
    try:
        out = run(
            ["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"],
            cwd=cwd,
        )
    except GitBaseError:
        return None

    out = out.strip()
    return out or None


def get_upstream_remote(*, cwd: str) -> str | None:
    """
    Args:
        cwd: the repository to read.

    Returns:
        The remote the current branch tracks, or None on a detached HEAD or
        a branch without one.
    """
    try:
        branch = run(["symbolic-ref", "HEAD"], cwd=cwd).removeprefix("refs/heads/")
        return run(["config", "--get", f"branch.{branch}.remote"], cwd=cwd) or None
    except GitBaseError:
        return None
