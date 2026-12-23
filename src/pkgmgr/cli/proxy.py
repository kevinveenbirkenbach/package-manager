from __future__ import annotations

import argparse
import os
import sys
from operator import itemgetter
from typing import Any

from pkgmgr.actions.proxy import exec_proxy_command
from pkgmgr.actions.repository.clone import CloneOptions, clone_repos
from pkgmgr.actions.repository.pull import PullOptions, pull_with_verification
from pkgmgr.actions.repository.push import push_in_parallel, push_repo_dirs
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.selection import (
    at_current_checkout,
    checkout_here,
    lacks_named_checkout,
    print_selection,
    print_targets,
)
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.selected import get_selected_repos, has_explicit_selection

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

PUSH_DESCRIPTION = """\
Pushes the current branch of each selected repository to the branch of the same
name, on every push URL of one remote: the one git is set to push the branch to,
else its upstream's, else origin. Without a selection it pushes the checkout
around the current directory.

Tags stay local unless you pass them on, for example with -a --follow-tags. Your
newest commit is signed first, unless it is signed already, or a branch or tag of
that remote or the upstream of the branch has it. When only another remote has it,
push says so and signs it, which gives it a new hash. An unsigned commit of
somebody else is never signed and stops the push. --no-sign pushes both kinds as
they are. Git hooks do not run.

It stops and overwrites nothing when the remote has commits whose work the branch
lacks, when the newest commit has no good signature, or when a setting in the
repository's own git config could run a program or reroute the push."""


def _add_proxy_identifier_arguments(parser: argparse.ArgumentParser) -> None:
    """
    Selection arguments for proxy subcommands.
    """
    parser.add_argument(
        "identifiers",
        nargs="*",
        help=("Identifier(s) for repositories. Default: Repository of current folder."),
    )
    parser.add_argument(
        "--all",
        action="store_true",
        default=False,
        help=(
            "Apply the subcommand to all repositories in the config. "
            "Some subcommands ask for confirmation. If you want to give this "
            "confirmation for all repositories, pipe 'yes'. E.g: "
            "yes | pkgmgr {subcommand} --all"
        ),
    )
    parser.add_argument(
        "--category",
        nargs="+",
        default=[],
        help=(
            "Filter repositories by category patterns derived from config "
            "filenames or repo metadata (use filename without .yml/.yaml, "
            "or /regex/ to use a regular expression)."
        ),
    )
    parser.add_argument(
        "--string",
        default="",
        help=(
            "Filter repositories whose identifier / name / path contains this "
            "substring (case-insensitive). Use /regex/ for regular expressions."
        ),
    )
    parser.add_argument(
        "--preview",
        action="store_true",
        help="Preview changes without executing commands",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List affected repositories and do nothing else",
    )
    parser.add_argument(
        "-a",
        "--args",
        nargs=argparse.REMAINDER,
        dest="extra_args",
        help="Additional parameters to be attached.",
        default=[],
    )


def _select_repo_for_current_directory(
    ctx: CLIContext,
) -> list[dict[str, Any]]:
    """
    Heuristic: find the repository whose local directory matches the
    current working directory or is the closest parent.

    Returns:
        That repository alone, or an empty list. Links are resolved; if several
        entries lead to one directory, the entry without a link wins.
    """
    cwd = os.path.realpath(os.getcwd())
    candidates: list[tuple[int, bool, dict[str, Any]]] = []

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

    # Pick the repo with the longest (most specific) path.
    return [max(candidates, key=itemgetter(0, 1))[2]]


def _description(tool: str, command: str) -> str:
    if command == "push":
        return PUSH_DESCRIPTION
    return (
        f"Executes '{tool} {command}' for the selected repositories. "
        "For more details see the underlying tool's help: "
        f"'{tool} {command} --help'"
    )


def register_proxy_commands(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Register proxy subcommands for git, docker, docker compose, ...
    """
    for command, subcommands in PROXY_COMMANDS.items():
        for subcommand in subcommands:
            parser = subparsers.add_parser(
                subcommand,
                help=f"Proxies '{command} {subcommand}' to repository/ies",
                description=_description(command, subcommand),
                formatter_class=argparse.RawTextHelpFormatter,
            )

            if subcommand in ["pull", "clone"]:
                parser.add_argument(
                    "--no-verification",
                    action="store_true",
                    default=False,
                    help="Disable verification via commit/gpg",
                )
            if subcommand in ("pull", "push"):
                parser.add_argument(
                    "-j",
                    "--jobs",
                    type=int,
                    default=min(os.cpu_count() or 4, 8),
                    help=(
                        f"Number of parallel {subcommand}s "
                        "(default: min(cpu_count, 8)). Use 1 for sequential."
                    ),
                )
            if subcommand == "push":
                parser.add_argument(
                    "--rewrite",
                    action="store_true",
                    default=False,
                    help=(
                        "Deliberate history rewrite: replace commits the remote "
                        "already has (amend, squash, drop); leases still apply."
                    ),
                )
                parser.add_argument(
                    "--no-sign",
                    action="store_true",
                    default=False,
                    help=(
                        "Push unsigned commits as they are instead of re-signing "
                        "them; leases still apply."
                    ),
                )
            if subcommand == "clone":
                parser.add_argument(
                    "--clone-mode",
                    choices=["ssh", "https", "shallow"],
                    default="ssh",
                    help=(
                        "Specify the clone mode: ssh, https, or shallow "
                        "(HTTPS shallow clone; default: ssh)"
                    ),
                )

            _add_proxy_identifier_arguments(parser)


def _push_here(args: argparse.Namespace) -> None:
    here = checkout_here()
    if here is None:
        print("[ERROR] Current directory is not inside a git checkout.")
        sys.exit(1)
    if args.list:
        print_targets(args.command, [(os.path.basename(here), here)])
        return
    push_repo_dirs(
        [(here, here)],
        args.extra_args,
        args.preview,
        not args.no_sign,
        jobs=args.jobs,
        rewrite=args.rewrite,
    )


def _selected(args: argparse.Namespace, ctx: CLIContext) -> list[dict[str, Any]]:
    if has_explicit_selection(args):
        return get_selected_repos(args, ctx.all_repositories)
    selected = at_current_checkout(ctx, _select_repo_for_current_directory(ctx))
    if not selected:
        print(
            "[ERROR] No repository matches the current directory. "
            "Specify identifiers or use --all/--category/--string."
        )
        sys.exit(1)
    return selected


def _run(
    tool: str,
    args: argparse.Namespace,
    ctx: CLIContext,
    selected: list[dict[str, Any]],
) -> bool:
    """
    Args:
        tool: the program behind the command, such as "git" or "docker compose".
        args: the parsed CLI arguments.
        ctx: the CLI context.
        selected: the repositories.

    Returns:
        Whether something was done for every repository that had to have it.

    Raises:
        SystemExit: the command failed in a repository.
    """
    repos = (selected, ctx.repositories_base_dir, ctx.all_repositories)
    if args.command == "clone":
        clone = CloneOptions(
            args.clone_mode, args.preview, args.no_verification, args.extra_args
        )
        return clone_repos(*repos, clone)
    if args.command == "pull":
        pull = PullOptions(
            args.extra_args, args.no_verification, args.preview, args.jobs
        )
        pull_with_verification(*repos, pull)
    elif args.command == "push":
        push_in_parallel(
            *repos,
            args.extra_args,
            args.preview,
            not args.no_sign,
            jobs=args.jobs,
            rewrite=args.rewrite,
        )
    else:
        exec_proxy_command(tool, *repos, args.command, args.extra_args, args.preview)
    return not lacks_named_checkout(args, ctx, selected)


def maybe_handle_proxy(args: argparse.Namespace, ctx: CLIContext) -> bool:
    """
    If the top-level command is one of the proxy subcommands
    (git / docker / docker compose), handle it here and exit; else return False.
    """
    tool = next(
        (tool for tool, commands in PROXY_COMMANDS.items() if args.command in commands),
        None,
    )
    if tool is None:
        return False

    if args.command == "push" and not has_explicit_selection(args):
        _push_here(args)
        sys.exit(0)

    selected = _selected(args, ctx)
    if args.list:
        print_selection(args.command, ctx, selected)
        sys.exit(0)
    sys.exit(0 if _run(tool, args, ctx, selected) else 1)
