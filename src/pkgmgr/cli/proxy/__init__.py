from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from pkgmgr.actions.proxy import exec_proxy_command
from pkgmgr.actions.repository.clone import clone_repos
from pkgmgr.actions.repository.pull import pull_with_verification
from pkgmgr.actions.repository.push import push_in_parallel, push_repo_dirs
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.errors import fail, fail_without_selection
from pkgmgr.cli.helptext import (
    ALL_HELP,
    CATEGORY_HELP,
    IDENTIFIERS_HELP,
    STRING_HELP,
    ExamplesHelpFormatter,
    examples,
)
from pkgmgr.cli.proxy.texts import PROXY_HELP, description
from pkgmgr.core.git import run
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.selected import get_selected_repos

PROXY_COMMANDS: dict[str, list[str]] = {
    "git": [
        "pull",
        "push",
        "diff",
        "add",
        "show",
        "checkout",
        "clone",
        "reset",
        "revert",
        "rebase",
        "status",
        "commit",
    ],
    "docker": [
        "start",
        "stop",
        "build",
    ],
    "docker compose": [
        "up",
        "down",
        "exec",
        "ps",
        "restart",
    ],
}


def _add_proxy_identifier_arguments(parser: argparse.ArgumentParser) -> None:
    """
    Args:
        parser: the parser of a git, docker or compose command that gets
            the selection (identifiers, --all, --category, --string; no
            --tag) and --preview, --list and --args.
    """
    parser.add_argument(
        "identifiers",
        nargs="*",
        help=IDENTIFIERS_HELP,
    )
    parser.add_argument(
        "--all",
        action="store_true",
        default=False,
        help=ALL_HELP,
    )
    parser.add_argument(
        "--category",
        nargs="+",
        default=[],
        help=CATEGORY_HELP,
    )
    parser.add_argument(
        "--string",
        default="",
        help=STRING_HELP,
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Dry run: print the command instead of running it.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="Has no effect.",
    )
    parser.add_argument(
        "-a",
        "--args",
        nargs=argparse.REMAINDER,
        dest="extra_args",
        help=(
            "Append everything after it to the git or docker command. Must come last."
        ),
        default=[],
    )


def _proxy_has_explicit_selection(args: argparse.Namespace) -> bool:
    """
    Same semantics as in the main dispatch:
    True if the user explicitly selected repositories.
    """
    identifiers = getattr(args, "identifiers", []) or []
    use_all = getattr(args, "all", False)
    categories = getattr(args, "category", []) or []
    string_filter = getattr(args, "string", "") or ""

    # Proxy commands currently do not support --tag, so it is not checked here.
    return bool(use_all or identifiers or categories or string_filter)


def _select_repo_for_current_directory(
    ctx: CLIContext,
) -> list[dict[str, Any]]:
    """
    Heuristic: find the repository whose local directory matches the
    current working directory or is the closest parent.
    """
    cwd = os.path.abspath(os.getcwd())
    candidates: list[tuple[str, dict[str, Any]]] = []

    for repo in ctx.all_repositories:
        repo_dir = repo.get("directory")
        if not repo_dir:
            try:
                repo_dir = get_repo_dir(ctx.repositories_base_dir, repo)
            except (AttributeError, KeyError, TypeError):
                repo_dir = None
        if not repo_dir:
            continue

        repo_dir_abs = os.path.abspath(os.path.expanduser(repo_dir))
        if cwd == repo_dir_abs or cwd.startswith(repo_dir_abs + os.sep):
            candidates.append((repo_dir_abs, repo))

    if not candidates:
        return []

    # Pick the repo with the longest (most specific) path.
    candidates.sort(key=lambda item: len(item[0]), reverse=True)
    return [candidates[0][1]]


def _add_push_options(parser: argparse.ArgumentParser) -> None:
    """
    Args:
        parser: the parser of push.
    """
    parser.add_argument(
        "--rewrite",
        action="store_true",
        default=False,
        help=(
            "Replace commits the remote already has, after an amend, a "
            "squash or a drop. pkgmgr reads the remote branch during "
            "the push and replaces what is there at that moment, also "
            "a commit that someone pushed after your last fetch. Fetch "
            "and look first."
        ),
    )
    parser.add_argument(
        "--no-sign",
        action="store_true",
        default=False,
        help=(
            "Push an unsigned commit as it is instead of signing it "
            "first; the leases still apply."
        ),
    )


def _add_command_options(parser: argparse.ArgumentParser, subcommand: str) -> None:
    """
    Args:
        parser: the parser of one proxy command.
        subcommand: its name; pull, push and clone get options of their
            own.
    """
    if subcommand in ["pull", "clone"]:
        parser.add_argument(
            "--no-verification",
            action="store_true",
            default=False,
            help=(
                "Skip the comparison with the `verified` commit and GPG "
                "keys that the config entry of a repository can name."
            ),
        )
    if subcommand in ("pull", "push"):
        parser.add_argument(
            "-j",
            "--jobs",
            type=int,
            default=min(os.cpu_count() or 4, 8),
            help=(
                f"How many repositories to {subcommand} at the same time. "
                "Default: the number of CPUs, at most 8. Use 1 to go one "
                "by one."
            ),
        )
    if subcommand == "push":
        _add_push_options(parser)
    if subcommand == "clone":
        parser.add_argument(
            "--clone-mode",
            choices=["ssh", "https", "shallow"],
            default="ssh",
            help=(
                "How to clone: ssh, https, or shallow, which is https "
                "with only the newest commit. Default: ssh."
            ),
        )


def register_proxy_commands(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get one command per
            entry of PROXY_COMMANDS.
    """
    for command, subcommands in PROXY_COMMANDS.items():
        for subcommand in subcommands:
            texts = PROXY_HELP[subcommand]
            parser = subparsers.add_parser(
                subcommand,
                help=texts.summary,
                description=description(command, subcommand),
                epilog=examples(*texts.commands),
                formatter_class=ExamplesHelpFormatter,
            )
            _add_command_options(parser, subcommand)
            _add_proxy_identifier_arguments(parser)


def _push_current_directory(args: argparse.Namespace) -> None:
    """
    Args:
        args: the parsed arguments of a push without a selection.

    Raises:
        SystemExit: with code 1 when the current directory is not inside
            a git working copy.
    """
    try:
        toplevel = run(["rev-parse", "--show-toplevel"])
    except GitBaseError:
        fail(
            f"push: the current directory {os.getcwd()} is not inside a "
            "git working copy; nothing was pushed. Change into one, or "
            "pass an identifier or --all.",
            1,
        )
    push_repo_dirs(
        [(toplevel, toplevel)],
        args.extra_args,
        args.preview,
        not args.no_sign,
        jobs=args.jobs,
        rewrite=args.rewrite,
    )


def _run_for_selected(
    command: str,
    args: argparse.Namespace,
    ctx: CLIContext,
    selected: list[dict[str, Any]],
) -> None:
    """
    Args:
        command: the tool behind the proxy command, such as git.
        args: the parsed arguments of the proxy command.
        ctx: the CLI context.
        selected: the config entries of the selected repositories.
    """
    if args.command == "clone":
        clone_repos(
            selected,
            ctx.repositories_base_dir,
            ctx.all_repositories,
            args.preview,
            args.no_verification,
            args.clone_mode,
        )
    elif args.command == "pull":
        pull_with_verification(
            selected,
            ctx.repositories_base_dir,
            ctx.all_repositories,
            args.extra_args,
            args.no_verification,
            args.preview,
            jobs=args.jobs,
        )
    elif args.command == "push":
        push_in_parallel(
            selected,
            ctx.repositories_base_dir,
            ctx.all_repositories,
            args.extra_args,
            args.preview,
            not args.no_sign,
            jobs=args.jobs,
            rewrite=args.rewrite,
        )
    else:
        exec_proxy_command(
            command,
            selected,
            ctx.repositories_base_dir,
            ctx.all_repositories,
            args.command,
            args.extra_args,
            args.preview,
        )


def maybe_handle_proxy(args: argparse.Namespace, ctx: CLIContext) -> bool:
    """
    If the top-level command is one of the proxy subcommands
    (git / docker / docker compose), handle it here and return True.
    """
    all_proxy_subcommands = {sub for subs in PROXY_COMMANDS.values() for sub in subs}

    if args.command not in all_proxy_subcommands:
        return False

    if args.command == "push" and not _proxy_has_explicit_selection(args):
        _push_current_directory(args)
        sys.exit(0)

    selected = (
        get_selected_repos(args, ctx.all_repositories)
        if _proxy_has_explicit_selection(args)
        else _select_repo_for_current_directory(ctx)
    )
    if not selected:
        fail_without_selection(args.command, args)

    for command, subcommands in PROXY_COMMANDS.items():
        if args.command in subcommands:
            _run_for_selected(command, args, ctx, selected)
            sys.exit(0)

    return True
