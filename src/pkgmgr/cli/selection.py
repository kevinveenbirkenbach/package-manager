from __future__ import annotations

import os
from operator import itemgetter
from typing import Any

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail
from pkgmgr.core.git import run
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.text import visible

Repository = dict[str, Any]


def _select_repo_for_current_directory(ctx: CLIContext) -> list[Repository]:
    """
    Args:
        ctx: the CLI context.

    Returns:
        The repository whose directory is the current one or its closest parent,
        alone, or an empty list. Links are resolved; if several entries lead to
        one directory, the entry without a link wins.
    """
    cwd = os.path.realpath(os.getcwd())
    candidates: list[tuple[int, bool, Repository]] = []

    for repo in ctx.all_repositories:
        try:
            repo_dir = resolve_repo_dir(ctx.repositories_base_dir, repo)
        except (AttributeError, KeyError, TypeError):
            continue

        configured = os.path.abspath(repo_dir)
        real = os.path.realpath(configured)
        if cwd == real or cwd.startswith(real + os.sep):
            candidates.append((len(real), real == configured, repo))

    if not candidates:
        return []
    return [max(candidates, key=itemgetter(0, 1))[2]]


def _checkout_below(around: str) -> str | None:
    """
    Args:
        around: the resolved directory of a repository.

    Returns:
        The closest directory from the current one up to around, itself left out,
        that has a .git of its own; None without one.
    """
    path = os.path.realpath(os.getcwd())
    while path.startswith(around + os.sep):
        if os.path.lexists(os.path.join(path, ".git")):
            return path
        path = os.path.dirname(path)
    return None


def _refuse_lost_checkout(around: str) -> None:
    """
    Args:
        around: the directory that a command would act on.

    Raises:
        SystemExit: with code 1 when the current directory lies in a checkout of
            its own inside of it that git cannot open, such as a worktree whose
            registration is gone or a clone with a broken .git. The command would
            run in the checkout around it instead.
    """
    around = os.path.realpath(around)
    lost = _checkout_below(around)
    if lost:
        fail(
            f"git cannot open the working copy {visible(lost)}, which lies inside "
            f"{visible(around)}; nothing was done. A worktree whose registration is gone "
            "looks like this, and one that belongs to another user. 'git "
            "status' there names the reason. Change into the working copy you "
            "mean, or name the repository.",
            1,
        )


def checkout_here() -> str | None:
    """
    Returns:
        The top directory of the git checkout around the current directory, None
        outside one.

    Raises:
        SystemExit: as _refuse_lost_checkout raises it; git passes over a .git
            that it does not take for a repository.
    """
    try:
        here = run(["rev-parse", "--show-toplevel"])
    except GitBaseError:
        return None
    _refuse_lost_checkout(here)
    return here


def at_current_checkout(
    ctx: CLIContext, selected: list[Repository]
) -> list[Repository]:
    """
    Args:
        ctx: the CLI context.
        selected: the repositories that the current directory selects.

    Returns:
        The same, but pointed at the git checkout around the current directory if
        that lies inside their own one, so that a command started in a nested
        worktree or clone never acts on the checkout around it.

    Raises:
        SystemExit: as _refuse_lost_checkout raises it.
    """
    base = ctx.repositories_base_dir
    here = checkout_here() if selected else None
    if here is None:
        for repo in selected:
            _refuse_lost_checkout(resolve_repo_dir(base, repo))
        return selected
    return [
        {**repo, "directory": here}
        if here.startswith(os.path.realpath(resolve_repo_dir(base, repo)) + os.sep)
        else repo
        for repo in selected
    ]


def print_targets(command: str, targets: list[tuple[str, str]]) -> None:
    """
    Args:
        command: the pkgmgr command that --list keeps from running.
        targets: the name and directory of every repository it would act on.
    """
    print(f"[pkgmgr] Repositories that 'pkgmgr {command}' would act on:")
    lines = [f"  - {name}: {visible(path)}" for name, path in targets]
    print("\n".join(lines) if lines else "  none")


def print_selection(command: str, ctx: CLIContext, selected: list[Repository]) -> None:
    print_targets(
        command,
        [
            (
                get_repo_identifier(repo, ctx.all_repositories),
                resolve_repo_dir(ctx.repositories_base_dir, repo),
            )
            for repo in selected
        ],
    )


def lacks_named_checkout(
    args, ctx: CLIContext, selected: list[Repository], content: str = ""
) -> bool:
    """
    Args:
        args: the parsed CLI arguments.
        ctx: the CLI context.
        selected: the repositories.
        content: what a directory has to hold to count as cloned, such as
            ".git"; by default any directory counts.

    Returns:
        Whether one of them is named on the command line and not cloned, so that
        the command did nothing for it.
    """
    base = ctx.repositories_base_dir
    return bool(args.identifiers) and not all(
        os.path.exists(os.path.join(resolve_repo_dir(base, repo), content))
        for repo in selected
    )
