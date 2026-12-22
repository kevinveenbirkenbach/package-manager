from __future__ import annotations

import os
from typing import Any

from pkgmgr.cli.commands import (
    handle_archive,
    handle_branch,
    handle_changelog,
    handle_code_scanning,
    handle_config,
    handle_gc,
    handle_make,
    handle_mirror_command,
    handle_publish,
    handle_repos_command,
    handle_review,
    handle_tools_command,
    handle_version,
    handle_worktree,
    release_at_cwd,
)
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.credentials import handle_credentials
from pkgmgr.cli.errors import fail, report_empty_selection
from pkgmgr.cli.github_actions import handle_actions
from pkgmgr.cli.proxy import maybe_handle_proxy
from pkgmgr.cli.repo import handle_repo
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.selected import get_selected_repos, has_explicit_selection

REPOS_COMMANDS = frozenset(
    {"install", "deinstall", "delete", "status", "path", "shell", "create", "list"}
)
NAMES_NEW_REPOSITORIES = frozenset({"create"})
TOOLS_COMMANDS = frozenset({"explore", "terminal", "code", "workspace"})
COMMANDS_WITH_SELECTION = (
    REPOS_COMMANDS
    | TOOLS_COMMANDS
    | frozenset(
        {"update", "make", "release", "publish", "version", "changelog", "mirror"}
    )
)
_HANDLERS_WITHOUT_SELECTION = {
    "actions": handle_actions,
    "archive": handle_archive,
    "branch": handle_branch,
    "code-scanning": handle_code_scanning,
    "config": handle_config,
    "credentials": handle_credentials,
    "gc": handle_gc,
    "repo": handle_repo,
    "review": handle_review,
    "worktree": handle_worktree,
}


def _select_repo_for_current_directory(ctx: CLIContext) -> list[dict[str, Any]]:
    cwd = os.path.abspath(os.getcwd())
    matches = []

    for repo in ctx.all_repositories:
        repo_dir = repo.get("directory")
        if not repo_dir:
            try:
                repo_dir = get_repo_dir(ctx.repositories_base_dir, repo)
            except (AttributeError, KeyError, TypeError):
                continue

        repo_dir = os.path.abspath(os.path.expanduser(repo_dir))
        if cwd == repo_dir or cwd.startswith(repo_dir + os.sep):
            matches.append((repo_dir, repo))

    if not matches:
        return []

    matches.sort(key=lambda x: len(x[0]), reverse=True)
    return [matches[0][1]]


def dispatch_command(args, ctx: CLIContext) -> None:
    if maybe_handle_proxy(args, ctx):
        return

    direct = _HANDLERS_WITHOUT_SELECTION.get(args.command)
    if direct is not None:
        direct(args, ctx)
        return

    handler = _HANDLERS_WITH_SELECTION.get(args.command)
    if handler is None:
        fail(f"unknown command {args.command}; see `pkgmgr --help`.", 2)
    if args.command in NAMES_NEW_REPOSITORIES:
        handler(args, ctx, [])
        return
    selected = (
        get_selected_repos(args, ctx.all_repositories)
        if has_explicit_selection(args)
        else _select_repo_for_current_directory(ctx)
    )
    handler(args, ctx, selected)


def _names_repositories(args) -> bool:
    """
    Args:
        args: parsed CLI arguments.

    Returns:
        True when an identifier or a filter names the repositories; --all
        alone names none.
    """
    return bool(
        getattr(args, "identifiers", [])
        or getattr(args, "category", [])
        or getattr(args, "tag", [])
        or getattr(args, "string", "")
    )


def _run_update(args, ctx: CLIContext, selected: list[dict[str, Any]]) -> None:
    from pkgmgr.actions.update import UpdateManager

    if not selected and (_names_repositories(args) or not args.system):
        report_empty_selection("update", args)
        return
    UpdateManager().run(
        selected_repos=selected,
        repositories_base_dir=ctx.repositories_base_dir,
        bin_dir=ctx.binaries_dir,
        all_repos=ctx.all_repositories,
        no_verification=args.no_verification,
        system_update=args.system,
        preview=args.preview,
        quiet=args.quiet,
        update_dependencies=args.dependencies,
        clone_mode=args.clone_mode,
        silent=getattr(args, "silent", False),
        force_update=True,
    )


def _handle_mirror(args, ctx: CLIContext, selected: list[dict[str, Any]]) -> None:
    handle_mirror_command(ctx, args, selected)


_HANDLERS_WITH_SELECTION = {
    **dict.fromkeys(REPOS_COMMANDS, handle_repos_command),
    **dict.fromkeys(TOOLS_COMMANDS, handle_tools_command),
    "changelog": handle_changelog,
    "make": handle_make,
    "mirror": _handle_mirror,
    "publish": handle_publish,
    "release": release_at_cwd,
    "update": _run_update,
    "version": handle_version,
}
