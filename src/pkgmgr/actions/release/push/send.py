from __future__ import annotations

import shlex
from collections.abc import Callable
from functools import partial

from pkgmgr.actions.repository._trusted import PushRefusedError, push_remote
from pkgmgr.actions.repository.push import push_branch
from pkgmgr.core.text import visible

from ..closing import Released, retry_command
from ..git_ops import git_here, here, move_latest
from ..options import ReleaseOptions
from ..undo import ReleaseInterruptedError, Undo
from .servers import ask, is_passed, shown
from .way_on import still_here, way_on

Step = Callable[[], None]
Text = Callable[[], str]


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
        move_latest(tag, preview=preview)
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
            raise PushRefusedError(
                "Somebody changed what is checked out while the release was running, "
                "so nothing was pushed."
            )
        push_branch(".", [], sign=True, refs=(tag,), preview=options.preview)

    _send(
        tag,
        options.preview,
        push if pushes else None,
        lambda: way_on(released, options, undo),
        still_here(tag, options),
    )


def push_finished(tag: str, options: ReleaseOptions) -> None:
    """
    Args:
        tag: the version tag on a commit that the main branch has already.
        options: how it is released.

    Raises:
        PushRefusedError, ReleaseInterruptedError: as _send raises them.
    """
    way = (
        f"Repeat '{options.command('--finish')}' in {here()} when that is solved, it "
        f"sends the same {tag}. Once the next version is merged, a mirror that misses "
        f"this one gets it with '{git_here()} push <address of the mirror> {tag}'."
    )
    push = partial(
        push_branch, ".", [], sign=True, refs=(tag,), preview=options.preview
    )
    _send(tag, options.preview, push, lambda: way, way)
