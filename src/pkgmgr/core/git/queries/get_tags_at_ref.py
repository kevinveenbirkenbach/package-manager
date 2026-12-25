from __future__ import annotations

from ..errors import GitQueryError, GitRunError
from ..run import run


class GitTagsAtRefQueryError(GitQueryError):
    pass


def get_tags_at_ref(ref: str, *, cwd: str = ".") -> list[str]:
    """
    Args:
        ref: what names a commit.
        cwd: the repository to read.

    Returns:
        The tags of that commit, each name as it is. git allows characters in
        one that Python takes for a space or for the end of a line.

    Raises:
        GitTagsAtRefQueryError: git could not read them.
    """
    try:
        output = run(["tag", "--points-at", ref], cwd=cwd)
    except GitRunError as exc:
        raise GitTagsAtRefQueryError(
            f"Failed to query tags at ref {ref!r}.",
        ) from exc
    return [name for name in output.split("\n") if name]
