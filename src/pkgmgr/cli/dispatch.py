from __future__ import annotations

from typing import Any

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail, report_empty_selection
from pkgmgr.cli.selection import (
    _select_repo_for_current_directory,
    at_current_checkout,
    print_selection,
)
from pkgmgr.core.lazy import lazy
from pkgmgr.core.repository.selected import get_selected_repos, has_explicit_selection

REPOS_COMMANDS = frozenset({"install", "deinstall", "delete", "path", "shell", "list"})
TOOLS_COMMANDS = frozenset({"explore", "terminal", "code", "workspace"})
RUN_IN_CHECKOUT = frozenset(
    {"changelog", "make", "publish", "release", "shell", "version"}
)
OWN_LIST = frozenset({"delete", "list", "release", "unsaved"})
maybe_handle_proxy = lazy("pkgmgr.cli.proxy", "maybe_handle_proxy")
handle_mirror_command = lazy("pkgmgr.cli.commands.mirror", "handle_mirror_command")
handle_repos_command = lazy("pkgmgr.cli.commands.repos", "handle_repos_command")
_HANDLERS_WITHOUT_SELECTION = {
    "actions": lazy("pkgmgr.cli.github_actions.command", "handle_actions"),
    "archive": lazy("pkgmgr.cli.commands.archive", "handle_archive"),
    "branch": lazy("pkgmgr.cli.commands.branch", "handle_branch"),
    "code-scanning": lazy("pkgmgr.cli.commands.code_scanning", "handle_code_scanning"),
    "config": lazy("pkgmgr.cli.commands.config", "handle_config"),
    "create": lambda args, ctx: handle_repos_command(args, ctx, []),
    "credentials": lazy("pkgmgr.cli.credentials.command", "handle_credentials"),
    "gc": lazy("pkgmgr.cli.commands.worktree", "handle_gc"),
    "repo": lazy("pkgmgr.cli.repo.command", "handle_repo"),
    "review": lazy("pkgmgr.cli.commands.review", "handle_review"),
    "worktree": lazy("pkgmgr.cli.commands.worktree", "handle_worktree"),
}


def _selected(args, ctx: CLIContext) -> list[dict[str, Any]]:
    if has_explicit_selection(args):
        return get_selected_repos(args, ctx.all_repositories)
    selected = _select_repo_for_current_directory(ctx)
    if args.command in RUN_IN_CHECKOUT:
        return at_current_checkout(ctx, selected)
    return selected


def dispatch_command(args, ctx: CLIContext) -> None:
    direct = _HANDLERS_WITHOUT_SELECTION.get(args.command)
    if direct is not None:
        direct(args, ctx)
        return

    handler = _HANDLERS_WITH_SELECTION.get(args.command)
    if handler is None:
        if maybe_handle_proxy(args, ctx):
            return
        fail(f"unknown command {args.command}; see `pkgmgr --help`.", 2)
    selected = _selected(args, ctx)
    if getattr(args, "list", False) and args.command not in OWN_LIST:
        print_selection(args.command, ctx, selected)
        return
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
    UpdateManager(args.jobs).run(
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
    **dict.fromkeys(
        TOOLS_COMMANDS, lazy("pkgmgr.cli.commands.tools", "handle_tools_command")
    ),
    "changelog": lazy("pkgmgr.cli.commands.changelog", "handle_changelog"),
    "make": lazy("pkgmgr.cli.commands.make", "handle_make"),
    "mirror": _handle_mirror,
    "publish": lazy("pkgmgr.cli.commands.publish", "handle_publish"),
    "release": lazy("pkgmgr.cli.commands.release", "handle_release"),
    "unsaved": lazy("pkgmgr.cli.commands.repos", "handle_unsaved"),
    "update": _run_update,
    "version": lazy("pkgmgr.cli.commands.version", "handle_version"),
}
