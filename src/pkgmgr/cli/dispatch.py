from __future__ import annotations

import sys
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
    handle_release,
    handle_repos_command,
    handle_review,
    handle_tools_command,
    handle_version,
    handle_worktree,
)
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.credentials import handle_credentials
from pkgmgr.cli.github_actions import handle_actions
from pkgmgr.cli.proxy import _select_repo_for_current_directory, maybe_handle_proxy
from pkgmgr.cli.repo import handle_repo
from pkgmgr.cli.selection import at_current_checkout, print_selection
from pkgmgr.core.repository.selected import get_selected_repos, has_explicit_selection

REPOS_COMMANDS = frozenset({"install", "deinstall", "delete", "path", "shell", "list"})
TOOLS_COMMANDS = frozenset({"explore", "terminal", "code", "workspace"})
COMMANDS_WITH_SELECTION = (
    REPOS_COMMANDS
    | TOOLS_COMMANDS
    | frozenset(
        {"update", "make", "release", "publish", "version", "changelog", "mirror"}
    )
)
RUN_IN_CHECKOUT = frozenset(
    {"changelog", "make", "publish", "release", "shell", "version"}
)
OWN_LIST = frozenset({"delete", "list", "release"})
_HANDLERS_WITHOUT_SELECTION = {
    "actions": handle_actions,
    "archive": handle_archive,
    "branch": handle_branch,
    "code-scanning": handle_code_scanning,
    "config": handle_config,
    "create": lambda args, ctx: handle_repos_command(args, ctx, []),
    "credentials": handle_credentials,
    "gc": handle_gc,
    "repo": handle_repo,
    "review": handle_review,
    "worktree": handle_worktree,
}


def _selected(args, ctx: CLIContext) -> list[dict[str, Any]]:
    if has_explicit_selection(args):
        return get_selected_repos(args, ctx.all_repositories)
    selected = _select_repo_for_current_directory(ctx)
    if args.command in RUN_IN_CHECKOUT:
        return at_current_checkout(ctx, selected)
    return selected


def dispatch_command(args, ctx: CLIContext) -> None:
    if maybe_handle_proxy(args, ctx):
        return

    direct = _HANDLERS_WITHOUT_SELECTION.get(args.command)
    if direct is not None:
        direct(args, ctx)
        return

    handler = _HANDLERS_WITH_SELECTION.get(args.command)
    if handler is None:
        print(f"Unknown command: {args.command}")
        sys.exit(2)
    selected = _selected(args, ctx)
    if getattr(args, "list", False) and args.command not in OWN_LIST:
        print_selection(args.command, ctx, selected)
        return
    handler(args, ctx, selected)


def _run_update(args, ctx: CLIContext, selected: list[dict[str, Any]]) -> None:
    from pkgmgr.actions.update import UpdateManager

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
    "release": handle_release,
    "update": _run_update,
    "version": handle_version,
}
