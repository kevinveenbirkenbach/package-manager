from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail, fail_without_selection
from pkgmgr.cli.tools.paths import resolve_repository_path
from pkgmgr.cli.tools.vscode import open_vscode_workspace, resolve_workspaces_dir
from pkgmgr.cli.tools.workspace import (
    AGENT_SETTINGS,
    WorkspaceError,
    add,
    check,
    directory,
    locate,
)
from pkgmgr.core.command.run import run_command
from pkgmgr.core.git.urls import without_secrets
from pkgmgr.core.repository.resolve import resolve_repos

Repository = dict[str, Any]


def _open_workspace(args, ctx: CLIContext, selected: list[Repository]) -> None:
    """
    Args:
        args: the parsed ``code`` or ``workspace open`` arguments.
        ctx: the CLI context.
        selected: the repositories to open in one VS Code workspace.

    Raises:
        SystemExit: with code 1 when no repository is selected, VS Code is
            not installed, or a repository has no identifier that fits a
            file name.
    """
    if not selected:
        fail_without_selection(args.command, args)
    try:
        open_vscode_workspace(ctx, selected, args.preview)
    except RuntimeError as error:
        fail(f"{args.command}: {error}", 1)


def handle_tools_command(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Args:
        args: the parsed arguments of explore, terminal, code or workspace.
        ctx: the CLI context.
        selected: the repositories the identifiers or the current directory
            select.

    Raises:
        SystemExit: with code 1 when explore, terminal or code got no
            repository, or as handle_workspace raises it.
    """
    if args.command == "workspace":
        handle_workspace(args, ctx, selected)
        return

    if not selected:
        fail_without_selection(args.command, args)

    if args.command == "explore":
        for repository in selected:
            repo_path = resolve_repository_path(repository, ctx)
            # Exception: setsid keeps the window open when Ctrl-C ends pkgmgr.
            run_command(["setsid", "nautilus", repo_path], preview=args.preview)
        return

    if args.command == "terminal":
        for repository in selected:
            repo_path = resolve_repository_path(repository, ctx)
            run_command(
                ["gnome-terminal", "--tab", f"--working-directory={repo_path}"],
                preview=args.preview,
            )
        return

    if args.command == "code":
        _open_workspace(args, ctx, selected)


def resolve_target(
    text: str | None, ctx: CLIContext, selected: list[Repository]
) -> Path:
    """
    Args:
        text: an absolute directory, a repository identifier, or None for
            the repository of the current working directory.
        ctx: the CLI context.
        selected: the repositories the current working directory selects.

    Returns:
        The resolved directory. Raises WorkspaceError when it is relative,
        missing, or no single managed repository.
    """
    if text is None:
        if len(selected) != 1:
            raise WorkspaceError(
                "no directory given and the current directory is in no "
                "managed repository"
            )
        return directory(resolve_repository_path(selected[0], ctx))
    if text.startswith(("/", "~")):
        return directory(text)
    try:
        repo = resolve_repos([text], ctx.all_repositories)[0]
    except SystemExit as exc:
        raise WorkspaceError(
            f"{without_secrets(text)} is no existing absolute directory nor a single "
            "managed repository"
        ) from exc
    return directory(resolve_repository_path(repo, ctx))


def _settings(args) -> Path | None:
    if args.agent is None:
        if args.settings:
            raise WorkspaceError("--settings only with --agent")
        return None
    return Path(args.settings or AGENT_SETTINGS[args.agent]).expanduser()


def _workspace(text: str | None) -> Path | None:
    return Path(text).expanduser().absolute() if text else None


def _run(args, ctx: CLIContext, selected: list[Repository]) -> int:
    if args.subcommand == "open":
        _open_workspace(args, ctx, selected)
        return 0
    if args.subcommand == "locate":
        target = resolve_target(args.folder, ctx, selected)
        root = Path(args.root or resolve_workspaces_dir(ctx)).expanduser()
        for workspace in locate(target, root):
            print(workspace)
        return 0
    if args.subcommand == "add":
        settings = _settings(args)
        target = resolve_target(args.target, ctx, selected)
        lines = add(target, _workspace(args.workspace), settings, args.dry_run)
        print("\n".join(lines))
        return 0
    if args.subcommand == "check":
        settings = _settings(args)
        target = resolve_target(args.target, ctx, selected)
        lines, code = check(target, _workspace(args.workspace), settings)
        print("\n".join(lines))
        return code
    raise WorkspaceError(f"unknown workspace subcommand: {args.subcommand}")


def handle_workspace(args, ctx: CLIContext, selected: list[Repository]) -> None:
    """
    Args:
        args: parsed ``pkgmgr workspace`` arguments.
        ctx: the CLI context.
        selected: the repositories the identifiers or the current working
            directory select.

    Returns:
        Never; exits 0 when done, 1 when ``check`` finds the directory not
        writable, 2 on a usage error.
    """
    try:
        code = _run(args, ctx, selected)
    except WorkspaceError as error:
        print(f"workspace: {error}", file=sys.stderr)
        sys.exit(2)
    sys.exit(code)
