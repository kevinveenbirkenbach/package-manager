from __future__ import annotations

from ..errors import GitCommandError, GitRunError
from ..run import run


class GitFetchError(GitCommandError):
    """Raised when fetching from a remote fails."""


def fetch(
    remote: str = "origin",
    *,
    prune: bool = False,
    tags: bool = False,
    refspecs: tuple[str, ...] = (),
    cwd: str = ".",
    preview: bool = False,
) -> None:
    """
    Args:
        remote: the remote to fetch from.
        prune: forget the branches that it has no more.
        tags: fetch all of its tags; git refuses to replace one that is here.
        refspecs: what to fetch in place of the refspecs in the config, which update
            the branches of the remote.
        cwd: the repository to fetch into.
        preview: print the command instead of running it.

    Raises:
        GitFetchError: git could not fetch, or refused to replace a tag.
    """
    args = ["fetch", remote]
    if prune:
        args.append("--prune")
    if tags:
        args.append("--tags")
    args += refspecs

    try:
        run(args, cwd=cwd, preview=preview)
    except GitRunError as exc:
        raise GitFetchError(
            f"Failed to fetch from remote {remote!r}.",
            cwd=cwd,
        ) from exc
