from __future__ import annotations

import shlex
from dataclasses import replace

from pkgmgr.actions.publish.git_tags import publish_command
from pkgmgr.actions.repository._trusted import push_remote
from pkgmgr.core.git import run
from pkgmgr.core.text import visible

from ..closing import Released, retry_command
from ..git_ops import MAIN_BRANCHES, git_here, here, release_subject
from ..options import ReleaseOptions
from ..undo import Undo
from .servers import Answers, ask, is_outrun, is_passed


def still_here(tag: str, options: ReleaseOptions) -> str:
    again = f"'{retry_command(tag, options)}' in {here()}"
    return f"The release commit and {tag} are still here, {again} sends them again."


def by_hand(tag: str, options: ReleaseOptions) -> str:
    """
    Returns:
        How the package of a version goes out that is no longer the last commit.
    """
    if options.no_publish:
        return ""
    return (
        f"\nIts package is still missing then: '{git_here()} switch --detach {tag}' "
        f"and '{publish_command(tag, '.')}' in {here()} upload it."
    )


def _dropping(tag: str, target: str) -> str:
    """
    Args:
        tag: the version tag on HEAD.
        target: the commit the branch goes back to.

    Returns:
        The commands for that. They stop when something is staged, because git would
        drop it without a word.
    """
    return (
        f"{git_here()} diff --cached --stat --exit-code &&\n"
        f"  {git_here()} reset --keep {target} &&\n"
        f"  {git_here()} tag -d {tag}"
    )


def _first_to(branch: str) -> str:
    """
    Args:
        branch: the released branch, HEAD for a release without one.

    Returns:
        The commands that go there. Work on a detached HEAD stops them, because no
        branch would hold it afterwards, and so does a branch when the release was
        made without one.
    """
    if branch == "HEAD":
        return f"  {git_here()} rev-parse --abbrev-ref HEAD | grep -x HEAD &&\n  "
    return (
        f"  {git_here()} symbolic-ref HEAD &&\n"
        f"  {git_here()} switch {shlex.quote(branch)} &&\n  "
    )


def _on_it(released: Released) -> str:
    found = f"describe --exact-match --match {released.tag}"
    return f"{_first_to(released.branch)}{git_here()} {found} &&\n  "


def _unsendable(released: Released, reason: str) -> str:
    """
    Args:
        released: a version of an earlier run, which is on no server, and its branch.
        reason: why no server takes it any more.

    Returns:
        That, with the command that takes the release back when HEAD holds nothing
        else.
    """
    tag = released.tag
    said = f"{reason}, so {tag} cannot be sent any more."
    if run(["show", "-s", "--format=%s", "HEAD"]) != release_subject(tag[1:]):
        return said
    return (
        f"{said} This takes it back, then release anew:\n"
        f"{_on_it(released)}{_dropping(tag, 'HEAD^')}"
    )


def _apart(released: Released, remote: str, options: ReleaseOptions) -> str:
    """
    Args:
        released: a version that a server has, and its branch, which goes on there
            without the release commit.
        remote: the remote of that server.
        options: how it is released.

    Returns:
        That, with the command that brings the commit into the branch.
    """
    tag = released.tag
    where = shlex.join([remote, f"refs/heads/{released.branch}"])
    return (
        f"The server has {tag}, but {visible(released.branch)} has other commits there "
        "and not the release commit, so it refuses this push each time. This merges "
        f"them:\n{_first_to(released.branch)}"
        f"{git_here()} pull --no-rebase --no-edit {where} &&\n"
        f"  {git_here()} push {where}{by_hand(tag, options)}"
    )


def _online(released: Released, remote: str, options: ReleaseOptions) -> str:
    branch = released.branch
    if is_outrun(branch, remote) and not is_passed(branch, remote):
        return _apart(released, remote, options)
    return still_here(released.tag, options)


def _why_not(released: Released, remote: str, answers: Answers) -> str:
    """
    Returns:
        Why no server takes a version any more, empty when one still can.
    """
    if answers.taken:
        return f"A server has another {released.tag}"
    if is_outrun(released.branch, remote):
        return f"{visible(released.branch)} has newer commits on the server"
    return ""


def _through_a_pull_request(
    released: Released, remote: str, options: ReleaseOptions
) -> str:
    tag, branch = released.tag, released.branch
    if branch not in MAIN_BRANCHES or remote != "origin":
        return ""
    finish = replace(options, close=False, expect_tree=None).command("--finish")
    return (
        f"\nIf {branch} takes changes only through a pull request, bring the commit "
        "there on a branch of its own:\n"
        f"{_on_it(released)}"
        f"{git_here()} push origin HEAD:refs/heads/chore/release-{tag} &&\n"
        f"  {_dropping(tag, f'refs/remotes/origin/{branch}')}\n"
        f"After its merge run '{finish}' in {here()}."
    )


def way_on(released: Released, options: ReleaseOptions, undo: Undo | None) -> str:
    """
    Args:
        released: the version that a server refused, and the branch that went with
            it.
        options: how it is released.
        undo: takes back what this run has made; None when an earlier one made it.

    Returns:
        What the refused push leaves in the checkout, and how to go on.
    """
    tag = released.tag
    left = still_here(tag, options)
    remote = push_remote(".", released.branch)
    try:
        answers = ask(tag, remote)
    except RuntimeError:
        return left
    if answers.is_anywhere():
        return _online(released, remote, options)
    if answers.silent:
        return f"{answers.silent} does not say whether it has {tag}.\n{left}"
    reason = _why_not(released, remote, answers)
    if undo and (reason or not released.is_checked_out()):
        return undo.take_back()
    if reason:
        return _unsendable(released, reason)
    return f"{left}{_through_a_pull_request(released, remote, options)}"
