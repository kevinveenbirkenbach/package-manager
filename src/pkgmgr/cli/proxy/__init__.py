from __future__ import annotations

import argparse
import os
import sys
from typing import Any

from pkgmgr.actions.proxy import exec_proxy_command
from pkgmgr.actions.repository.clone import CloneOptions
from pkgmgr.actions.repository.pull import PullOptions, pull_with_verification
from pkgmgr.actions.repository.push import push_in_parallel, push_repo_dirs
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail, fail_without_selection
from pkgmgr.cli.output.helptext import (
    ALL_HELP,
    CATEGORY_HELP,
    IDENTIFIERS_HELP,
    LIST_HELP,
    STRING_HELP,
    ExamplesHelpFormatter,
    examples,
)
from pkgmgr.cli.proxy.texts import PROXY_HELP, description
from pkgmgr.cli.selection import (
    _select_repo_for_current_directory,
    at_current_checkout,
    checkout_here,
    lacks_named_checkout,
    print_selection,
    print_targets,
)
from pkgmgr.core.lazy import lazy
from pkgmgr.core.repository.selected import get_selected_repos, has_explicit_selection
from pkgmgr.core.text import visible

select_for_clone = lazy("pkgmgr.actions.config.clone_address", "select_for_clone")
clone_and_keep = lazy("pkgmgr.actions.config.clone_address", "clone_and_keep")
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
        help=LIST_HELP,
    )
    parser.add_argument(
        "-a",
        "--args",
        nargs=argparse.REMAINDER,
        dest="extra_args",
        help=(
            "Pass everything after it to the git or docker command, each word "
            "as typed. Must come last."
        ),
        default=[],
    )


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
            help=(
                "How to clone: ssh, https, or shallow, which is https "
                "without older commits. Default: what the address says, "
                "else clone_mode in the config entry, else ssh."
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


def _push_here(args: argparse.Namespace) -> None:
    here = checkout_here()
    if here is None:
        fail(
            f"push: the current directory {visible(os.getcwd())} is not inside a "
            "git working copy; nothing was pushed. Change into one, or pass an "
            "identifier or --all.",
            1,
        )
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
        select = select_for_clone if args.command == "clone" else get_selected_repos
        return select(args, ctx.all_repositories)
    selected = at_current_checkout(ctx, _select_repo_for_current_directory(ctx))
    if not selected:
        fail_without_selection(args.command, args)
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
        return clone_and_keep(*repos, clone, ctx.user_config_path)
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
