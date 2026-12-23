from __future__ import annotations

from ..errors import GitCommandError, GitRunError
from ..run import run


class GitTagAnnotatedError(GitCommandError):
    """Raised when creating an annotated tag fails."""


def tag_annotated(
    tag: str,
    message: str,
    target: str,
    *,
    cwd: str = ".",
    preview: bool = False,
) -> None:
    """
    Create an annotated tag.

    Equivalent to:
      git tag -a --cleanup=whitespace <tag> <target> -m "<message>"

    With its default cleanup git drops every line that starts with a #, such
    as a heading of the message.
    """
    cmd = ["tag", "-a", "--cleanup=whitespace", tag, target, "-m", message]
    try:
        run(cmd, cwd=cwd, preview=preview)
    except GitRunError as exc:
        raise GitTagAnnotatedError(
            f"Failed to create annotated tag {tag!r}.",
            cwd=cwd,
        ) from exc
