from __future__ import annotations

import shlex
from collections.abc import Callable

from pkgmgr.actions.repository._trusted import PushRefusedError, push_remote
from pkgmgr.actions.repository.push import push_branch
from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import SemVer, find_latest_version

from ..closing import Released, current_branch, retry_command
from ..git_ops import git_here, here, server_refs, update_latest_tag
from ..options import ReleaseOptions
from ..undo import ReleaseInterruptedError, Undo
from .servers import ask, is_passed, shown
from .way_on import still_here, way_on

Step = Callable[[], None]
Text = Callable[[], str]
CHANGED = (
    "Somebody changed what is checked out while the release was running, so nothing "
    "was pushed."
)


def _is_highest(tag: str) -> bool:
    newest = find_latest_version(
        ref.removeprefix("refs/tags/") for ref in server_refs("origin", "refs/tags/*")
    )
    return newest is None or newest[1] <= SemVer.parse(tag)


def _move_latest(tag: str, *, preview: bool) -> None:
    """
    Args:
        tag: the version tag that was just released; `latest` stays where it is
            when the server has a higher one.
        preview: only print the commands.
    """
    try:
        if _is_highest(tag):
            update_latest_tag(tag, preview=preview)
        else:
            print(f"[INFO] Skipping 'latest' update (tag {tag} is not the highest).")
    except GitRunError as exc:
        print(f"[WARN] Failed to update floating 'latest' tag for {tag}: {exc}")
        print(
            "The release itself is done. Once that is solved, and while no newer "
            "version is out, move the tag with:\n"
            f"  {git_here()} tag -f -a -m latest latest '{tag}^{{}}' &&\n"
            f"  {git_here()} push --force origin refs/tags/latest"
        )


def _send(
    tag: str,
    preview: bool,
    push: Step | None,
    way: Text,
    interrupted: str,
) -> None:
    """
    Args:
        tag: the version tag that is sent, with `latest` after it.
        preview: only print the commands.
        push: sends everything but `latest`, None when the servers have that.
        way: finds out what a refusal leaves here, and how to go on.
        interrupted: the same after Ctrl-C, when no server is asked any more.

    Raises:
        PushRefusedError: a server refused it; the text says how to go on.
        ReleaseInterruptedError: the same after Ctrl-C.
    """
    try:
        try:
            if push:
                push()
        except (RuntimeError, OSError) as exc:
            if preview:
                raise
            raise PushRefusedError(f"{exc}\n{way()}") from exc
        _move_latest(tag, preview=preview)
    except KeyboardInterrupt as exc:
        if preview:
            raise
        raise ReleaseInterruptedError(interrupted) from exc


def _refuse_missing(released: Released, remote: str, options: ReleaseOptions) -> None:
    """
    Args:
        released: the version of an earlier run, and its branch, which goes on after
            it on the server.
        remote: where the branch goes.
        options: how it is released.

    Raises:
        PushRefusedError: a server misses the tag, has another one of that name or
            does not answer; the text says how to go on.
    """
    tag = released.tag
    answers = ask(tag, remote)
    if answers.silent:
        raise PushRefusedError(
            f"{answers.silent} does not say whether it has {tag}.\n"
            f"{still_here(tag, options)}"
        )
    if answers.taken:
        raise PushRefusedError(
            f"{shown(answers.taken)} has another {tag}, which stays there. Release the "
            "next version, that one can go to every server."
        )
    if answers.missing:
        raise PushRefusedError(
            f"{visible(released.branch)} has newer commits on the server, so {tag} "
            f"cannot go with it any more, and {shown(answers.missing)} misses it. This "
            f"sends it:\n  {git_here()} push -- {shlex.quote(remote)} refs/tags/{tag}\n"
            f"Then '{retry_command(tag, options)}' in {here()} does the rest."
        )


def push_release(
    released: Released, options: ReleaseOptions, undo: Undo | None
) -> None:
    """
    Args:
        released: the version with its tag on HEAD, and the branch that goes with it.
        options: how it is released.
        undo: takes back what this run has made; None when an earlier one made it.

    Raises:
        PushRefusedError, ReleaseInterruptedError: as _send raises them.
    """
    tag, branch = released.tag, released.branch
    remote = push_remote(".", branch)
    pushes = bool(undo) or not is_passed(branch, remote)
    if not pushes:
        _refuse_missing(released, remote, options)
        print(
            f"[INFO] Every server has {tag} already, and {visible(branch)} has newer "
            f"commits on {visible(remote)}, so neither is pushed again."
        )

    def push() -> None:
        if not (options.preview or released.is_checked_out()):
            raise PushRefusedError(CHANGED)
        push_branch(".", [], sign=True, refs=(tag,), preview=options.preview)

    _send(
        tag,
        options.preview,
        push if pushes else None,
        lambda: way_on(released, options, undo),
        still_here(tag, options),
    )


def push_finished(released: Released, head: str, options: ReleaseOptions) -> None:
    """
    Args:
        released: the version with its tag on a commit that the main branch has
            already, and that branch.
        head: the commit of the branch, which the server has.
        options: how it is released.

    Raises:
        PushRefusedError, ReleaseInterruptedError: as _send raises them.
    """
    tag = released.tag
    way = (
        f"Repeat '{options.command('--finish')}' in {here()} when that is solved, it "
        f"sends the same {tag}. Once the next version is merged, a mirror that misses "
        f"this one gets it with '{git_here()} push <address of the mirror> {tag}'."
    )

    def push() -> None:
        now = (current_branch(), run(["rev-parse", "HEAD"]))
        if not options.preview and now != (released.branch, head):
            raise PushRefusedError(CHANGED)
        push_branch(".", [], sign=True, refs=(tag,), preview=options.preview)

    _send(tag, options.preview, push, lambda: way, way)
