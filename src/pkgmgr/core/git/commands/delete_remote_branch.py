from __future__ import annotations

from ..errors import GitCommandError, GitRunError
from ..run import run


class GitDeleteRemoteBranchError(GitCommandError):
    """Raised when deleting a remote branch fails."""


def delete_remote_branch(
    remote: str, branch: str, expected: str, cwd: str = "."
) -> None:
    """
    Args:
        remote: the remote to delete on.
        branch: the branch name.
        expected: the commit it must still have there.
        cwd: any directory inside the repository.

    Raises:
        GitDeleteRemoteBranchError: the branch moved on the remote or the push
            failed.
    """
    ref = f"refs/heads/{branch}"
    try:
        run(
            ["push", f"--force-with-lease={ref}:{expected}", "--", remote, f":{ref}"],
            cwd=cwd,
        )
    except GitRunError as exc:
        raise GitDeleteRemoteBranchError(
            f"Failed to delete remote branch {branch!r} on {remote!r}.",
            cwd=cwd,
        ) from exc
