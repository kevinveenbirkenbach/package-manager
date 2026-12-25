from __future__ import annotations

import re
import shlex

from ...text import visible
from ..errors import GitBaseError, GitCommandError, GitRunError
from ..run import run

LOGIN = re.compile(r"(?<=://)(?!git@[^@/]*/)(?:[^/]*@|[^/:]*:(?!\d*/).*@)", re.DOTALL)


class GitDeleteRemoteBranchError(GitCommandError):
    pass


def _why_left(
    url: str, ref: str, expected: str, cwd: str, flags: tuple[str, ...]
) -> str | None:
    """
    Args:
        url: a push address of the remote.
        ref: the full name of the branch.
        expected: the commit it should have had there.
        cwd: any directory inside the repository.
        flags: git options in front of the command.

    Returns:
        Why the branch may still be there, or None when the server lacks it. An
        address that an `insteadOf` of the git config leads to another server
        cannot be asked.
    """
    unknown = "cannot be checked"
    try:
        if run([*flags, "ls-remote", "--get-url", "--", url], cwd=cwd) != url:
            return unknown
        listed = run([*flags, "ls-remote", "--", url, ref], cwd=cwd)
    except GitBaseError:
        return unknown
    rows = (line.partition("\t") for line in listed.splitlines())
    tips = {name: tip for tip, _, name in rows}
    if ref not in tips:
        return None
    if tips[ref] == expected:
        return "still has it"
    return "has other commits of it, look at them first"


def delete_remote_branch(
    remote: str,
    branch: str,
    expected: str,
    cwd: str,
    flags: tuple[str, ...] = (),
) -> None:
    """
    Args:
        remote: the remote to delete on, at each of its push addresses.
        branch: the branch name.
        expected: the commit it must still have there.
        cwd: any directory inside the repository.
        flags: git options in front of each command.

    Raises:
        GitDeleteRemoteBranchError: the push failed, and a push address still
            has the branch or cannot be read. One that never had it, for which
            git fails as well, is no error.
    """
    ref = f"refs/heads/{branch}"
    lease = f"--force-with-lease={ref}:{expected}"
    try:
        run([*flags, "push", lease, "--", remote, f":{ref}"], cwd=cwd)
    except GitRunError as exc:
        asked = [*flags, "remote", "get-url", "--push", "--all", "--", remote]
        urls = run(asked, cwd=cwd).splitlines()
        reasons = {url: _why_left(url, ref, expected, cwd, flags) for url in urls}
        left = [
            f"{visible(LOGIN.sub('***@', url))} {why}"
            for url, why in reasons.items()
            if why
        ]
        if not left:
            return
        raise GitDeleteRemoteBranchError(
            f"Remote branch {branch!r} may still be on {remote!r}: {'; '.join(left)}. "
            "To delete it by hand: git push --delete ADDRESS "
            f"{visible(shlex.quote(branch))}",
            cwd=cwd,
        ) from exc
