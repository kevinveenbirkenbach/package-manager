from __future__ import annotations

from ..errors import GitCommandError, GitRunError
from ..run import run


class GitFfToUpstreamError(GitCommandError):
    pass


def ff_to_upstream(*, cwd: str, preview: bool) -> None:
    """
    Unlike `git pull --ff-only` it neither fetches nor reads FETCH_HEAD, which
    a concurrent fetch in the same checkout can fill with a second list of
    merge heads ("Cannot fast-forward to multiple branches").

    Args:
        cwd: the repository to run in.
        preview: print the command instead of running it.

    Raises:
        GitFfToUpstreamError: the branch has diverged from its upstream.
    """
    try:
        run(["merge", "-q", "--ff-only", "@{upstream}"], cwd=cwd, preview=preview)
    except GitRunError as exc:
        raise GitFfToUpstreamError(
            "Failed to fast-forward to the upstream branch.",
            cwd=cwd,
        ) from exc
