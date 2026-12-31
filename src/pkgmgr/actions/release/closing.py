from __future__ import annotations

import shlex
from dataclasses import dataclass, replace

from pkgmgr.actions.branch import close_branch_at
from pkgmgr.actions.publish.git_tags import tags_beside
from pkgmgr.actions.repository._trusted import push_remote, try_git
from pkgmgr.actions.repository.guards.closed_main import refuse_closed_main
from pkgmgr.actions.repository.guards.github_rules import refuse_closed_on_github
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import get_current_branch, resolve_base_branch

from .git_ops import MAIN_BRANCHES, git_here, here, refuse_odd_name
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
        previewed: the commit that a preview would give the tag, empty when the tag
            is there.
    """

    tag: str
    branch: str
    previewed: str = ""

    @property
    def commit(self) -> str:
        return run(["rev-parse", f"refs/tags/{self.tag}^{{commit}}"])

    def is_checked_out(self) -> bool:
        """
        Returns:
            Whether its branch is checked out and has nothing after the release.
        """
        head = run(["rev-parse", "HEAD"])
        return current_branch() == self.branch and head == self.commit


def retry_command(tag: str, options: ReleaseOptions) -> str:
    """
    Args:
        tag: the version that goes on.
        options: how it is released.

    Returns:
        The command that sends it again. It names the version when its commit has
        another one too. One that closes the branch too names the tree of the
        version, so that it never closes the branch of another one.
    """
    if len(tags_beside(tag, ".")) > 1:
        options = replace(options, version_tag=tag)
    if options.close and not options.preview:
        tree = run(["rev-parse", f"refs/tags/{tag}^{{tree}}"])
        options = replace(options, retry=True, expect_tree=tree)
    return options.command("--retry")


def refuse_closed_target(
    branch: str, options: ReleaseOptions, way: str, asks: bool = False
) -> None:
    """
    Args:
        branch: the released branch.
        options: whether it is to be closed.
        way: what works instead.
        asks: ask GitHub too, about the branch itself as well.

    Raises:
        RuntimeError: closing it would push the main branch, which takes changes
            only through a pull request; or GitHub says so about the branch.
    """
    if branch in MAIN_BRANCHES:
        return
    if asks:
        refuse_closed_on_github(branch, push_remote(".", branch), way, ".")
    if options.close:
        base = resolve_base_branch(*MAIN_BRANCHES)
        refuse_closed_main(base, way, ".", "origin" if asks else "")


def preview_closing(branch: str, options: ReleaseOptions) -> None:
    if options.close and branch not in MAIN_BRANCHES:
        action = "answer with yes" if options.force else "ask"
        print(f"[PREVIEW] Would {action} at the end: {closing_question(branch)}")


def _closing(branch: str) -> str:
    """
    Args:
        branch: a branch as a shell takes it.

    Returns:
        The command that closes it. One that has quotes in it stands without others
        around it, so that it does the same wherever it is pasted from.
    """
    command = f"pkgmgr branch close {branch}"
    shown = command if "'" in branch else f"'{command}'"
    return f"{shown} in {here()}"


def _way_on(released: Released) -> str:
    """
    Returns:
        The command that goes on from where closing the branch has stopped.
    """
    ref = f"refs/heads/{released.branch}"
    if try_git(".", "rev-parse", "--verify", "--quiet", ref) is not None:
        return f"{_closing(shlex.quote(released.branch))} goes on with closing it."
    commit, base = released.commit, resolve_base_branch(*MAIN_BRANCHES)
    merged = ("merge-base", "--is-ancestor", commit, f"refs/remotes/origin/{base}")
    if try_git(".", *merged) is None:
        return (
            f"It is not here any more, and {released.tag} is not merged. Close the "
            f"branch that has it now with {_closing('<name>')}."
        )
    there = ("merge-base", f"refs/remotes/origin/{released.branch}", commit)
    lease = f"--force-with-lease={ref}:{try_git('.', *there) or commit}"
    return (
        "It is merged and deleted here. This deletes it on origin too, unless it has "
        f"other commits there:\n  {git_here()} push "
        f"{shlex.join([lease, '--', 'origin', f':{ref}'])}"
    )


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

    again = _closing(shlex.quote(branch))
    if not may_close_branch(branch, force):
        raise ReleasedBranchKeptError(
            f"The release is done, but branch {branch!r} stays, because nobody "
            f"confirmed closing it. To close it, run {again}."
        )
    commit = released.commit
    if not released.is_checked_out():
        raise ReleasedBranchKeptError(
            f"The release is done, but branch {branch!r} stays, because somebody "
            "changed what is checked out since. Closing it merges all of its commits. "
            f"To do that, run {again}."
        )

    print(f"[INFO] Closing branch {branch} after successful release...")
    try:
        close_branch_at(branch, commit)
    except KeyboardInterrupt as exc:
        raise ReleaseInterruptedError(
            f"The release is done, but its branch was not closed.\n{_way_on(released)}"
        ) from exc
    except RuntimeError as exc:
        raise ReleasedBranchKeptError(
            f"The release is done, but closing branch {branch!r} failed: {exc}\n"
            f"Solve that first. {_way_on(released)}"
        ) from exc
