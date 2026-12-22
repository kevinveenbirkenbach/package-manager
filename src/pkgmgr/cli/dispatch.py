from __future__ import annotations

import os
import sys
from typing import Any

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.lazy import lazy
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.selected import get_selected_repos, has_explicit_selection

REPOS_COMMANDS = frozenset(
    {"install", "deinstall", "delete", "path", "shell", "create", "list"}
)
TOOLS_COMMANDS = frozenset({"explore", "terminal", "code", "workspace"})
maybe_handle_proxy = lazy("pkgmgr.cli.proxy", "maybe_handle_proxy")
handle_mirror_command = lazy("pkgmgr.cli.commands.mirror", "handle_mirror_command")
_HANDLERS_WITHOUT_SELECTION = {
    "actions": lazy("pkgmgr.cli.github_actions.command", "handle_actions"),
    "archive": lazy("pkgmgr.cli.commands.archive", "handle_archive"),
    "branch": lazy("pkgmgr.cli.commands.branch", "handle_branch"),
    "code-scanning": lazy("pkgmgr.cli.commands.code_scanning", "handle_code_scanning"),
    "config": lazy("pkgmgr.cli.commands.config", "handle_config"),
    "credentials": lazy("pkgmgr.cli.credentials.command", "handle_credentials"),
    "gc": lazy("pkgmgr.cli.commands.worktree", "handle_gc"),
    "repo": lazy("pkgmgr.cli.repo.command", "handle_repo"),
    "review": lazy("pkgmgr.cli.commands.review", "handle_review"),
    "worktree": lazy("pkgmgr.cli.commands.worktree", "handle_worktree"),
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
    direct = _HANDLERS_WITHOUT_SELECTION.get(args.command)
    if direct is not None:
        direct(args, ctx)
        return

    handler = _HANDLERS_WITH_SELECTION.get(args.command)
    if handler is None:
        if maybe_handle_proxy(args, ctx):
            return
        print(f"Unknown command: {args.command}")
        sys.exit(2)
    selected = (
        get_selected_repos(args, ctx.all_repositories)
        if has_explicit_selection(args)
        else _select_repo_for_current_directory(ctx)
    )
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
    **dict.fromkeys(
        REPOS_COMMANDS, lazy("pkgmgr.cli.commands.repos", "handle_repos_command")
    ),
    **dict.fromkeys(
        TOOLS_COMMANDS, lazy("pkgmgr.cli.commands.tools", "handle_tools_command")
    ),
    "changelog": lazy("pkgmgr.cli.commands.changelog", "handle_changelog"),
    "make": lazy("pkgmgr.cli.commands.make", "handle_make"),
    "mirror": _handle_mirror,
    "publish": lazy("pkgmgr.cli.commands.publish", "handle_publish"),
    "release": lazy("pkgmgr.cli.commands.release", "release_at_cwd"),
    "update": _run_update,
    "version": lazy("pkgmgr.cli.commands.version", "handle_version"),
}
