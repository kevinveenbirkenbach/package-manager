from __future__ import annotations

import shlex
import sys
from typing import Any

from pkgmgr.actions.install import install_repos
from pkgmgr.actions.repository.create import create_repo
from pkgmgr.actions.repository.deinstall import deinstall_repos
from pkgmgr.actions.repository.delete import delete_repos
from pkgmgr.actions.repository.list import list_repositories
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.tools.paths import resolve_repository_path
from pkgmgr.core.command.run import run_command

Repository = dict[str, Any]


def _shell_line(words: list[str]) -> str:
    """
    Args:
        words: what was typed behind `shell -c`.

    Returns:
        One word as it is, a line for the shell; several as one program with its
        arguments, quoted so that the shell takes each as typed.
    """
    return words[0] if len(words) == 1 else shlex.join(words)


def handle_repos_command(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Handle core repository commands (install/deinstall/delete/list/path/shell/create).
    """

    # ------------------------------------------------------------
    # install
    # ------------------------------------------------------------
    if args.command == "install":
        install_repos(
            selected,
            ctx.repositories_base_dir,
            ctx.binaries_dir,
            ctx.all_repositories,
            args.no_verification,
            args.preview,
            args.quiet,
            args.clone_mode,
            args.dependencies,
            force_update=getattr(args, "update", False),
            silent=getattr(args, "silent", False),
        )
        return

    # ------------------------------------------------------------
    # deinstall
    # ------------------------------------------------------------
    if args.command == "deinstall":
        deinstall_repos(
            selected,
            ctx.repositories_base_dir,
            ctx.binaries_dir,
            ctx.all_repositories,
            preview=args.preview,
        )
        return

    # ------------------------------------------------------------
    # delete
    # ------------------------------------------------------------
    if args.command == "delete":
        delete_repos(
            selected,
            ctx.repositories_base_dir,
            ctx.all_repositories,
            preview=args.preview,
            list_only=args.list,
        )
        return

    # ------------------------------------------------------------
    # path
    # ------------------------------------------------------------
    if args.command == "path":
        if not selected:
            print("[pkgmgr] No repositories selected for path.")
            return

        for repository in selected:
            try:
                repo_dir = resolve_repository_path(repository, ctx)
            except (AttributeError, KeyError, TypeError, ValueError) as exc:
                ident = (
                    f"{repository.get('provider', '?')}/"
                    f"{repository.get('account', '?')}/"
                    f"{repository.get('repository', '?')}"
                )
                print(f"[WARN] Could not resolve directory for {ident}: {exc}")
                continue

            print(repo_dir)
        return

    # ------------------------------------------------------------
    # shell
    # ------------------------------------------------------------
    if args.command == "shell":
        if not args.shell_command:
            print("[ERROR] 'shell' requires a command via -c/--command.")
            sys.exit(2)

        command_to_run = _shell_line(args.shell_command)
        for repository in selected:
            repo_dir = resolve_repository_path(repository, ctx)
            print(f"Executing in '{repo_dir}': {command_to_run}")
            run_command(
                ["/bin/sh", "-c", command_to_run],
                cwd=repo_dir,
                preview=args.preview,
            )
        return

    # ------------------------------------------------------------
    # create
    # ------------------------------------------------------------
    if args.command == "create":
        if not args.identifiers:
            print(
                "[ERROR] 'create' requires at least one identifier "
                "in the format provider/account/repository."
            )
            sys.exit(1)

        _create_all(args, ctx)
        return

    # ------------------------------------------------------------
    # list
    # ------------------------------------------------------------
    if args.command == "list":
        list_repositories(
            selected,
            ctx.repositories_base_dir,
            ctx.binaries_dir,
            status_filter=getattr(args, "status", "") or "",
            extra_tags=getattr(args, "tag", []) or [],
            show_description=getattr(args, "description", False),
        )
        return

    print(f"[ERROR] Unknown repos command: {args.command}")
    sys.exit(2)


def _create_all(args, ctx: CLIContext) -> None:
    """
    Args:
        args: the parsed create arguments with identifiers, remote, preview.
        ctx: the CLI context with the merged config and paths.

    Raises:
        SystemExit: with code 1 after every identifier was attempted, when
            any of them was refused; each refusal is printed to stderr.
    """
    refused = 0
    for identifier in args.identifiers:
        try:
            create_repo(
                identifier,
                ctx.config_merged,
                ctx.user_config_path,
                ctx.binaries_dir,
                remote=args.remote,
                preview=args.preview,
            )
        except SystemExit as exc:
            print(exc.code, file=sys.stderr)
            refused += 1
    if refused:
        sys.exit(1)
