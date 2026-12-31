from __future__ import annotations

from pkgmgr.actions.repository.guards.closed_main import refuse_closed_main
from pkgmgr.actions.repository.guards.github_rules import warn_of_pulls
from pkgmgr.core.git import run
from pkgmgr.core.git.commands import (
    GitPushError,
    checkout,
    fetch,
    merge_no_ff,
    pull,
    push,
)
from pkgmgr.core.prompt import confirmed

from .tips import (
    after_refused_push,
    delete_both,
    feature_branch,
    local_tip,
    origin_tip,
    require_merged,
    require_pushed,
)


def _closable(name: str | None, base: str, cwd: str) -> tuple[str, str]:
    """
    Returns:
        The branch and the base branch it can be merged into.

    Raises:
        RuntimeError: as feature_branch raises it, or the base takes changes only
            through a pull request, or GitHub does not tell.
    """
    branch, base = feature_branch(name, base, cwd)
    way = (
        "Merge it through a pull request; 'pkgmgr branch cleanup --apply' removes "
        "merged branches."
    )
    refuse_closed_main(base, way, cwd, "origin", certain=True)
    return branch, base


def _merge_and_delete(branch: str, base: str, tip: str, cwd: str) -> None:
    """
    Args:
        branch: the branch to close.
        base: the branch that gets it.
        tip: the commit that is merged, also when the branch has others by now.
        cwd: any directory inside the repository.

    Raises:
        RuntimeError: as close_branch raises it.
    """
    fetch("origin", cwd=cwd)
    remote = origin_tip(branch, tip, cwd)
    require_pushed(base, tip, cwd)
    checkout(base, cwd=cwd)
    pull("origin", f"refs/heads/{base}", cwd=cwd)
    before = run(["rev-parse", "FETCH_HEAD"], cwd=cwd)
    merge_no_ff(tip, f"Merge branch '{branch}' into {base}", cwd=cwd)
    require_merged(branch, tip, base, cwd)
    try:
        push("origin", f"refs/heads/{base}", cwd=cwd)
    except GitPushError as exc:
        way = after_refused_push(branch, base, before, cwd)
        raise RuntimeError(f"{exc}\n{way}") from exc

    delete_both(branch, tip, remote, "merged and deleted", cwd)


def close_branch(
    name: str | None,
    base_branch: str = "main",
    cwd: str = ".",
    force: bool = False,
) -> None:
    """
    Args:
        name: the branch, or None for the one checked out.
        base_branch: the branch to merge into, as feature_branch takes it.
        cwd: any directory inside the repository.
        force: skip the question, before which the open pull requests are named that
            go into the branch.

    Raises:
        RuntimeError: the branch cannot be closed, or the answer was no; also
            when origin has commits of it that the local branch lacks, when
            either got some while closing, when the base has other commits that
            origin lacks, when the merge did not bring the branch into it, or
            when the base takes changes only through a pull request or GitHub
            does not tell. A server that refuses the push of the base leaves the
            merge here, and the text names what takes it back.
    """
    branch, base = _closable(name, base_branch, cwd)
    warn_of_pulls(branch, "origin", cwd)
    if not force and not confirmed(
        f"Merge branch {branch!r} into {base!r} and delete it afterwards?"
    ):
        raise RuntimeError(f"Branch {branch!r} was not closed, nothing was changed.")
    _merge_and_delete(branch, base, local_tip(branch, cwd), cwd)


def close_branch_at(branch: str, tip: str) -> None:
    """
    Args:
        branch: a branch of this checkout.
        tip: the commit of it that goes into the main branch, and no later one.

    Raises:
        RuntimeError: as close_branch raises it; a branch that has other commits by
            now stays.
    """
    _, base = _closable(branch, "main", ".")
    _merge_and_delete(branch, base, tip, ".")
