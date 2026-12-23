from __future__ import annotations

from ..errors import GitBaseError
from ..run import run


def get_current_branch(cwd: str = ".") -> str | None:
    """
    Return the current branch name, or None if it cannot be determined.

    Note: In detached HEAD state this will return 'HEAD'. A tag of the same name
    does not change the answer, as it does with --abbrev-ref.
    """
    try:
        output = run(["rev-parse", "--symbolic-full-name", "HEAD"], cwd=cwd)
    except GitBaseError:
        return None
    return output.removeprefix("refs/heads/") or None
