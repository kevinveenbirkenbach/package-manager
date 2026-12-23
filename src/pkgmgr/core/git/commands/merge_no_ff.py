from __future__ import annotations

from ..errors import GitCommandError, GitRunError
from ..run import run


class GitMergeError(GitCommandError):
    """Raised when merging a commit fails."""


def merge_no_ff(commit: str, message: str, cwd: str = ".") -> None:
    """
    Args:
        commit: the commit id to merge; a branch name could name a tag too.
        message: the subject of the merge commit.
        cwd: any directory inside the repository.

    Raises:
        GitMergeError: the merge failed or stopped at a conflict.
    """
    try:
        run(["merge", "--no-ff", "-m", message, commit], cwd=cwd)
    except GitRunError as exc:
        raise GitMergeError(f"{message!r} failed.", cwd=cwd) from exc
