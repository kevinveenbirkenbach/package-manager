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
