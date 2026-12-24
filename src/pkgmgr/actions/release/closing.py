from __future__ import annotations

import shlex
from dataclasses import dataclass

from pkgmgr.actions.branch import close_branch
from pkgmgr.actions.repository.guards.closed_main import refuse_closed_main
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import get_current_branch, resolve_base_branch

from .git_ops import MAIN_BRANCHES, here, refuse_odd_name
from .options import ReleaseOptions
from .prompts import closing_question, may_close_branch
from .undo import ReleaseInterruptedError


class ReleasedBranchKeptError(RuntimeError):
    pass


def current_branch() -> str:
    try:
        return get_current_branch() or "main"
    except GitRunError:
        return "main"


def released_branch() -> str:
    """
    Returns:
        The branch that is checked out, for a release.

    Raises:
        RuntimeError: as refuse_odd_name raises it.
    """
    branch = current_branch()
    refuse_odd_name(branch)
    return branch


@dataclass(frozen=True)
class Released:
    """
    Attributes:
        tag: the version tag of a release.
        branch: the branch it was made on.
    """

    tag: str
    branch: str

    def is_checked_out(self) -> bool:
        """
        Returns:
            Whether its branch is checked out and has nothing after the release.
        """
        commits = run(["rev-parse", "HEAD", f"refs/tags/{self.tag}^{{commit}}"])
        return current_branch() == self.branch and len({*commits.split()}) == 1


def refuse_closed_target(branch: str, options: ReleaseOptions, way: str) -> None:
    """
    Args:
        branch: the released branch.
        options: whether it is to be closed.
        way: what works instead.

    Raises:
        RuntimeError: closing it would push the main branch, which takes changes
            only through a pull request.
    """
    if options.close and branch not in MAIN_BRANCHES:
        refuse_closed_main(resolve_base_branch(*MAIN_BRANCHES), way, ".")


def preview_closing(branch: str, options: ReleaseOptions) -> None:
    if options.close and branch not in MAIN_BRANCHES:
        action = "answer with yes" if options.force else "ask"
        print(f"[PREVIEW] Would {action} at the end: {closing_question(branch)}")


def close_released_branch(released: Released, force: bool) -> None:
    """
    Args:
        released: the version that went out, and its branch.
        force: whether --force already said yes.

    Raises:
        ReleasedBranchKeptError: the user said no, nobody could answer, somebody
            changed what is checked out, or closing failed.
        ReleaseInterruptedError: Ctrl-C while it was closed.
    """
    branch = released.branch
    if branch in MAIN_BRANCHES:
        print(f"[INFO] The current branch is {branch}, which is never closed.")
        return

    again = f"'pkgmgr branch close {shlex.quote(branch)}' in {here()}"
    if not may_close_branch(branch, force):
        raise ReleasedBranchKeptError(
            f"The release is done, but branch {branch!r} stays, because nobody "
            f"confirmed closing it. To close it, run {again}."
        )
    if not released.is_checked_out():
        raise ReleasedBranchKeptError(
            f"The release is done, but branch {branch!r} stays, because somebody "
            "changed what is checked out since. Closing it merges all of its commits. "
            f"To do that, run {again}."
        )

    print(f"[INFO] Closing branch {branch} after successful release...")
    try:
        close_branch(name=branch, base_branch="main", cwd=".", force=True)
    except KeyboardInterrupt as exc:
        raise ReleaseInterruptedError(
            f"The release is done, {again} goes on with closing the branch."
        ) from exc
    except RuntimeError as exc:
        raise ReleasedBranchKeptError(
            f"The release is done, but closing branch {branch!r} failed: {exc}\n"
            f"Once that is solved, {again} goes on."
        ) from exc
