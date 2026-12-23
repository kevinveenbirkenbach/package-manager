from __future__ import annotations

from pkgmgr.actions.repository.guards.closed_main import refuse_closed_main
from pkgmgr.core.git.commands import (
    GitDeleteRemoteBranchError,
    checkout,
    delete_local_branch,
    delete_remote_branch,
    fetch,
    merge_no_ff,
    pull,
    push,
)
from pkgmgr.core.prompt import confirmed

from .tips import feature_branch, local_tip, origin_tip, require_tip


def close_branch(
    name: str | None,
    base_branch: str = "main",
    fallback_base: str = "master",
    cwd: str = ".",
    force: bool = False,
) -> None:
    """
    Merge a feature branch into the base branch and delete it afterwards.

    Args:
        name: the branch, or None for the one checked out.
        base_branch: the branch to merge into.
        fallback_base: the base when base_branch does not exist.
        cwd: any directory inside the repository.
        force: skip the question.

    Raises:
        RuntimeError: the branch cannot be closed, or the answer was no; also
            when origin has commits of it that the local branch lacks, when
            either got some while closing, or when the base takes changes only
            through a pull request.
    """
    branch, base = feature_branch(name, (base_branch, fallback_base), cwd)
    refuse_closed_main(
        base,
        "Merge it there; 'pkgmgr branch cleanup --apply' removes merged branches.",
        cwd,
    )
    if not force and not confirmed(
        f"Merge branch '{branch}' into '{base}' and delete it afterwards?"
    ):
        raise RuntimeError(f"Branch {branch!r} was not closed, nothing was changed.")

    fetch("origin", cwd=cwd)
    tip = local_tip(branch, cwd)
    remote = origin_tip(branch, tip, cwd)
    checkout(base, cwd=cwd)
    pull("origin", f"refs/heads/{base}", cwd=cwd)
    merge_no_ff(tip, f"Merge branch '{branch}' into {base}", cwd=cwd)
    push("origin", f"refs/heads/{base}", cwd=cwd)

    require_tip(branch, tip, cwd)
    delete_local_branch(branch, cwd=cwd, force=True)
    if remote is None:
        return
    try:
        delete_remote_branch("origin", branch, remote, cwd=cwd)
    except GitDeleteRemoteBranchError as exc:
        raise RuntimeError(
            f"Branch {branch!r} is merged and deleted here, but stays on origin: {exc}"
        ) from exc
