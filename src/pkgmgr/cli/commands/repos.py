from __future__ import annotations

import os
import sys
from typing import Any

from pkgmgr.actions.install import install_repos
from pkgmgr.actions.repository.create import create_repo
from pkgmgr.actions.repository.deinstall import deinstall_repos
from pkgmgr.actions.repository.delete import delete_repos
from pkgmgr.actions.repository.list import list_repositories
from pkgmgr.actions.repository.status import status_repos
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.errors import fail, fail_without_selection, report_empty_selection
from pkgmgr.core.command.run import run_command
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

Repository = dict[str, Any]
CHANGES_SELECTED_REPOSITORIES = frozenset({"install", "deinstall", "delete"})


def _resolve_repository_directory(repository: Repository, ctx: CLIContext) -> str:
    """
    Resolve the local filesystem directory for a repository.

    Priority:
      1. Use repository["directory"] if present.
      2. Fallback to get_repo_dir(...) using the repositories base directory
         from the CLI context.
    """
    repo_dir = repository.get("directory")
    if repo_dir:
        return repo_dir

    base_dir = getattr(ctx, "repositories_base_dir", None) or getattr(
        ctx, "repositories_dir", None
    )
    if not base_dir:
        raise RuntimeError(
            "Cannot resolve repositories base directory from context; "
            "expected ctx.repositories_base_dir or ctx.repositories_dir."
        )
    return get_repo_dir(base_dir, repository)


def handle_repos_command(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Handle core repository commands (install/update/deinstall/delete/status/list/path/shell/create).
    """

    if args.command in CHANGES_SELECTED_REPOSITORIES and not selected:
        report_empty_selection(args.command, args)
        return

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
        )
        return

    # ------------------------------------------------------------
    # status
    # ------------------------------------------------------------
    if args.command == "status":
        status_repos(
            selected,
            ctx.repositories_base_dir,
            ctx.all_repositories,
            args.extra_args,
            list_only=args.list,
            system_status=args.system,
            preview=args.preview,
        )
        return

    # ------------------------------------------------------------
    # path
    # ------------------------------------------------------------
    if args.command == "path":
        _print_paths(args, ctx, selected)
        return

    # ------------------------------------------------------------
    # shell
    # ------------------------------------------------------------
    if args.command == "shell":
        _run_shell(args, ctx, selected)
        return

    # ------------------------------------------------------------
    # create
    # ------------------------------------------------------------
    if args.command == "create":
        if not args.identifiers:
            fail(
                "create: no identifier given. Name the new repository as "
                "provider/account/repository.",
                2,
            )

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

    fail(f"unknown command {args.command}; see `pkgmgr --help`.", 2)


def _print_paths(args, ctx: CLIContext, selected: list[Repository]) -> None:
    """
    Args:
        args: the parsed path arguments.
        ctx: the CLI context.
        selected: the repositories whose directories go to stdout, one per
            line; a directory that cannot be resolved is reported on stderr.

    Raises:
        SystemExit: with code 1 when no repository is selected.
    """
    if not selected:
        fail_without_selection("path", args)

    for repository in selected:
        try:
            repo_dir = _resolve_repository_directory(repository, ctx)
        except (AttributeError, KeyError, TypeError, ValueError) as exc:
            ident = (
                f"{repository.get('provider', '?')}/"
                f"{repository.get('account', '?')}/"
                f"{repository.get('repository', '?')}"
            )
            print(
                f"[WARN] Could not resolve directory for {ident}: {exc}",
                file=sys.stderr,
            )
            continue

        print(repo_dir)


def _run_shell(args, ctx: CLIContext, selected: list[Repository]) -> None:
    """
    Args:
        args: the parsed shell arguments with shell_command and preview.
        ctx: the CLI context.
        selected: the repositories the command runs in, in order.

    Raises:
        SystemExit: with code 2 without a command, 1 when no repository is
            selected or the directory of one is missing, or the exit code
            of the first failing command.
    """
    if not args.shell_command:
        fail(
            "shell: no command given. Put it after -c, for example "
            "`pkgmgr shell --all -c git status`.",
            2,
        )
    if not selected:
        fail_without_selection("shell", args)

    command_to_run = " ".join(args.shell_command)
    for repository in selected:
        repo_dir = _resolve_repository_directory(repository, ctx)
        if not args.preview and not os.path.isdir(repo_dir):
            identifier = get_repo_identifier(repository, ctx.all_repositories)
            fail(
                f"shell: {identifier} has no directory {repo_dir}; the "
                "command did not run there or in the repositories after it. "
                f"`pkgmgr clone {identifier}` clones it.",
                1,
            )
        print(f"Executing in '{repo_dir}': {command_to_run}")
        run_command(
            command_to_run,
            cwd=repo_dir,
            preview=args.preview,
        )


def _create_one(identifier: str, args, ctx: CLIContext) -> bool:
    """
    Args:
        identifier: the repository to create, as the user gave it.
        args: the parsed create arguments with remote and preview.
        ctx: the CLI context with the merged config and paths.

    Returns:
        False when the create was refused; the reason is on stderr.
    """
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
        return False
    except ValueError as error:
        print(
            f"[ERROR] create: {identifier} was not created: {error} "
            "Give it as provider/account/repository, for example "
            "github.com/alice/mytool.",
            file=sys.stderr,
        )
        return False
    except FileNotFoundError as error:
        missing = str(error.filename or "")
        if not args.preview or not os.path.isabs(missing) or os.path.isdir(missing):
            raise
        print(
            f"[ERROR] create: the dry run for {identifier} stops at a git "
            f"step that needs the directory {missing}, which only a real "
            "run creates. The steps after it, such as setting the origin "
            "remote and the push of --remote, are not shown.",
            file=sys.stderr,
        )
        return False
    return True


def _create_all(args, ctx: CLIContext) -> None:
    """
    Args:
        args: the parsed create arguments with identifiers, remote, preview.
        ctx: the CLI context with the merged config and paths.

    Raises:
        SystemExit: with code 1 after every identifier was attempted, when
            any of them was refused; each refusal is printed to stderr.
    """
    created = [_create_one(identifier, args, ctx) for identifier in args.identifiers]
    if not all(created):
        sys.exit(1)
