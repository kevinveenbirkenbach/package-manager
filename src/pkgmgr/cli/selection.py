from __future__ import annotations

import os
from typing import Any

from pkgmgr.cli.context import CLIContext
from pkgmgr.core.git import run
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

Repository = dict[str, Any]


def checkout_here() -> str | None:
    """
    Returns:
        The top directory of the git checkout around the current directory, None
        outside one.
    """
    try:
        return run(["rev-parse", "--show-toplevel"])
    except GitBaseError:
        return None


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
    """
    here = checkout_here() if selected else None
    if here is None:
        return selected
    base = ctx.repositories_base_dir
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
    lines = [f"  - {name}: {path}" for name, path in targets]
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
