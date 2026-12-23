from __future__ import annotations

import shlex

from pkgmgr.core.git.commands import (
    GitDeleteRemoteBranchError,
    checkout,
    delete_local_branch,
    delete_remote_branch,
)
from pkgmgr.core.git.queries import get_current_branch
from pkgmgr.core.prompt import confirmed

from .tips import feature_branch, local_tip, only_here, origin_tip, require_tip


def _commits(count: int) -> str:
    return "1 commit that is" if count == 1 else f"{count} commits that are"


def _question(branch: str, remote: str | None, lost: int) -> str:
    where = "here and on origin" if remote else "here"
    fate = (
        f"This loses {_commits(lost)} on no other branch or tag."
        if lost
        else "All its commits are on another branch or tag as well."
    )
    return f"Delete branch '{branch}' {where} without merging it? {fate}"


def drop_branch(
    name: str | None,
    base_branch: str = "main",
    fallback_base: str = "master",
    cwd: str = ".",
    force: bool = False,
) -> None:
    """
    Delete a branch locally and on origin without merging it.

    Args:
        name: the branch, or None for the one checked out, which switches to
            the base branch first.
        base_branch: the branch that is never deleted.
        fallback_base: the base when base_branch does not exist.
        cwd: any directory inside the repository.
        force: skip the question.

    Raises:
        RuntimeError: the branch cannot be dropped, or the answer was no; also
            when it has commits that exist only here, or origin has some the
            local branch lacks.
    """
    branch, base = feature_branch(name, (base_branch, fallback_base), cwd)
    tip = local_tip(branch, cwd)
    remote = origin_tip(branch, tip, cwd)
    unpushed = only_here(branch, tip, remote, cwd)
    if unpushed:
        raise RuntimeError(
            f"Branch {branch!r} has {_commits(unpushed)} only on this computer. Push "
            "or merge it first. To throw the work away: "
            f"git branch -D -- {shlex.quote(branch)}"
        )
    if not force and not confirmed(
        _question(branch, remote, only_here(branch, tip, None, cwd))
    ):
        raise RuntimeError(f"Branch {branch!r} was not dropped, nothing was changed.")

    require_tip(branch, tip, cwd)
    if get_current_branch(cwd=cwd) == branch:
        checkout(base, cwd=cwd)
    delete_local_branch(branch, cwd=cwd, force=True)
    if remote is None:
        return
    try:
        delete_remote_branch("origin", branch, remote, cwd=cwd)
    except GitDeleteRemoteBranchError as exc:
        raise RuntimeError(
            f"Branch {branch!r} is deleted here, but stays on origin: {exc}"
        ) from exc
