from __future__ import annotations

from ..errors import GitQueryError, GitRunError
from ..run import run


class GitBaseBranchNotFoundError(GitQueryError):
    """Raised when neither preferred nor fallback base branch exists."""


def _is_branch_missing_error(exc: GitRunError) -> bool:
    """
    Heuristic: Detect errors that indicate the branch/ref does not exist.

    We intentionally *do not* swallow other errors like:
      - not a git repository
      - permission issues
      - corrupted repository
    """
    msg = str(exc).lower()

    # Common git messages when verifying a non-existing ref/branch.
    patterns = [
        "needed a single revision",
        "unknown revision or path not in the working tree",
        "not a valid object name",
        "ambiguous argument",
        "bad revision",
        "fatal: invalid object name",
        "fatal: ambiguous argument",
    ]

    return any(p in msg for p in patterns)


def resolve_base_branch(
    preferred: str = "main",
    fallback: str = "master",
    cwd: str = ".",
    scan: bool = False,
) -> str:
    """
    Resolve the base branch to use.

    Args:
        preferred: the base branch that was asked for.
        fallback: the branch taken when `preferred` is main and there is no
            main; any other name that does not exist is an error, so that a
            typing mistake never picks another branch.
        cwd: any directory inside the repository.
        scan: run git hardened.

    Raises:
        GitBaseBranchNotFoundError: no such branch exists.
        GitRunError: any other git failure, e.g. not a git repository.
    """
    last_missing_error: GitRunError | None = None
    candidates = (preferred, fallback) if preferred == "main" else (preferred,)

    for candidate in candidates:
        try:
            run(["rev-parse", "--verify", candidate], cwd=cwd, scan=scan)
            return candidate
        except GitRunError as exc:
            if _is_branch_missing_error(exc):
                last_missing_error = exc
                continue
            raise  # anything else is a real problem -> bubble up

    wanted = " or ".join(repr(candidate) for candidate in candidates)
    raise GitBaseBranchNotFoundError(
        f"This repository has no base branch {wanted}."
    ) from last_missing_error
