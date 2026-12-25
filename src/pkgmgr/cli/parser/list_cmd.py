from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples

from .common import add_identifier_arguments


def add_list_subparser(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``list``.
    """
    list_parser = subparsers.add_parser(
        "list",
        help="Print the repositories of the config with their status.",
        description=(
            "Print one row per repository: name, status, categories, "
            "tags and directory. Without a selection these are all "
            "repositories of the config that are not marked ignore; an "
            "ignored one is shown when you name it. The status joins these "
            "flags: present or absent (the working copy exists or not), "
            "alias or alias-missing (the command is installed or not), "
            "ignored. Reads only."
        ),
        epilog=examples(
            "pkgmgr list",
            "pkgmgr list --status absent",
            "pkgmgr list mytool",
            "pkgmgr list --string infinito --description",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    list_parser.add_argument(
        "identifiers",
        nargs="*",
        help="Identifier(s) for repositories. Default: all of them.",
    )
    add_identifier_arguments(list_parser)
    list_parser.set_defaults(all=True)
    list_parser.add_argument(
        "--status",
        type=str,
        default="",
        help=(
            "Print only the repositories whose status contains the text or "
            "matches /regex/, ignoring case."
        ),
    )
    list_parser.add_argument(
        "--description",
        action="store_true",
        help=(
            "Also print a section per repository with provider, account, "
            "alias, homepage and description."
        ),
    )


def add_unsaved_subparser(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``unsaved``.
    """
    parser = subparsers.add_parser(
        "unsaved",
        help="Print which repositories hold work that is only on this computer.",
        description=(
            "Print one line for each repository or linked worktree that holds "
            "work which exists only on this computer: changed and new files, "
            "commits and git notes on no remote, stashes, ignored files that "
            "look like a secret, a repository inside this one, and a rebase or "
            "merge that stopped half way. "
            "Without a selection it looks at every cloned repository of the "
            "config, also at one marked ignore. Reads only.\n\n"
            "It asks no server: a commit counts as saved when a remote had it "
            "at the last fetch. The last lines name what it does not check.\n\n"
            "Exit codes: 0 nothing is unsaved, 3 something is, 1 something "
            "could not be read, a named repository is not cloned or a filter "
            "matches nothing, "
            "2 usage error or a name that is not in the config."
        ),
        epilog=examples(
            "pkgmgr unsaved",
            "pkgmgr unsaved mytool",
            "pkgmgr unsaved --string infinito --json",
        ),
    )
    parser.add_argument(
        "identifiers",
        nargs="*",
        help="Identifier(s) for repositories. Default: all of them.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="Select every repository in the config, which is the default here.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print every repository with its state and every name as JSON.",
    )
    add_identifier_arguments(parser)
    parser.set_defaults(all=True, include_ignored=True)
