from __future__ import annotations

from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.git.queries import (
    get_current_branch,
    list_remotes,
    resolve_base_branch,
)
from pkgmgr.core.git.run import run
from pkgmgr.core.text import visible

DETACHED = "HEAD"


def feature_branch(name: str | None, base: str, cwd: str) -> tuple[str, str]:
    """
    Args:
        name: the branch as given, or None for the one checked out.
        base: the base branch that was asked for; master counts as main where
            there is no main.
        cwd: any directory inside the repository.

    Returns:
        The branch and the base branch.

    Raises:
        RuntimeError: no branch is given or checked out, or it is the base.
    """
    branch = name or get_current_branch(cwd=cwd)
    if not branch or branch == DETACHED:
        raise RuntimeError("No branch is checked out here. Name the branch.")
    base = resolve_base_branch(base, cwd=cwd)
    if branch == base:
        raise RuntimeError(
            f"{base!r} is the base branch and is never deleted. Name another branch."
        )
    return branch, base


def local_tip(branch: str, cwd: str) -> str:
    """
    Args:
        branch: a branch name, never read as a tag or commit.
        cwd: any directory inside the repository.

    Returns:
        Its commit.

    Raises:
        RuntimeError: there is no such local branch.
    """
    try:
        return run(
            ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}^{{commit}}"],
            cwd=cwd,
        )
    except GitRunError as exc:
        raise RuntimeError(f"There is no local branch {branch!r}.") from exc


def require_tip(branch: str, tip: str, cwd: str) -> None:
    """
    Args:
        branch: a branch about to be deleted.
        tip: its commit when everything was checked.
        cwd: any directory inside the repository.

    Raises:
        RuntimeError: it has another commit now, which nobody checked.
    """
    if local_tip(branch, cwd) != tip:
        raise RuntimeError(
            f"Branch {branch!r} got new commits meanwhile, so it was not deleted. "
            "Run the command again."
        )


def _on_origin(branch: str, cwd: str) -> str | None:
    if "origin" not in list_remotes(cwd=cwd):
        return None
    ref = f"refs/heads/{branch}"
    listed = run(["ls-remote", "origin", ref], cwd=cwd).splitlines()
    commits = {name: commit for commit, _, name in (x.partition("\t") for x in listed)}
    return commits.get(ref)


def origin_tip(branch: str, tip: str, cwd: str) -> str | None:
    """
    Args:
        branch: a branch name.
        tip: its local commit.
        cwd: any directory inside the repository.

    Returns:
        Its commit on origin as it is now, not as the last fetch left it, or None
        when origin or the branch is missing.

    Raises:
        RuntimeError: origin has commits of the branch that tip lacks.
        GitRunError: origin cannot be read.
    """
    remote = _on_origin(branch, cwd)
    if remote is None:
        return None
    try:
        run(["merge-base", "--is-ancestor", remote, tip], cwd=cwd)
    except GitRunError as exc:
        raise RuntimeError(
            f"origin/{visible(branch)} has commits that your local branch {branch!r} "
            "does not have, so nothing was changed. Run 'git pull' on "
            f"{branch!r} and try again."
        ) from exc
    return remote


def only_here(branch: str, tip: str, pushed: str | None, cwd: str) -> int:
    """
    Args:
        branch: a branch name.
        tip: its local commit.
        pushed: a commit whose history does not count, or None.
        cwd: any directory inside the repository.

    Returns:
        How many commits of tip no other branch, no tag and not pushed holds.
    """
    return int(
        run(
            [
                "rev-list",
                "--count",
                tip,
                "--not",
                *filter(None, [pushed]),
                f"--exclude={branch}",
                "--branches",
                f"--exclude=origin/{branch}",
                "--remotes",
                "--tags",
            ],
            cwd=cwd,
        )
    )
