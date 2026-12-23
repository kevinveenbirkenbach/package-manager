from __future__ import annotations

from ..errors import GitCommandError, GitRunError
from ..run import run


class GitSetRemoteUrlError(GitCommandError):
    """Raised when setting a remote URL fails."""


def set_remote_url(
    remote: str,
    url: str,
    *,
    cwd: str = ".",
    push: bool = False,
    preview: bool = False,
) -> None:
    """
    Make url the only fetch or push URL of a remote.

    Equivalent to:
      git config --replace-all remote.<remote>.<url|pushurl> <url>

    `git remote set-url --push` refuses a remote that has several push URLs.
    """
    key = f"remote.{remote}.{'pushurl' if push else 'url'}"
    try:
        run(
            ["config", "--replace-all", key, url],
            cwd=cwd,
            preview=preview,
        )
    except GitRunError as exc:
        mode = "push" if push else "fetch"
        raise GitSetRemoteUrlError(
            f"Failed to set {mode} url for remote {remote!r} to {url!r}.",
            cwd=cwd,
        ) from exc
