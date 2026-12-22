from __future__ import annotations

import argparse

from .common import ExamplesHelpFormatter, add_identifier_arguments, examples


def add_list_subparser(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``list``.
    """
    list_parser = subparsers.add_parser(
        "list",
        help=(
            "Print the selected repositories with their status; --all "
            "prints every repository."
        ),
        description=(
            "Print one row per selected repository: identifier, status, "
            "categories, tags and directory. Without a selection that is "
            "the repository that holds the current directory, so use --all "
            "for the whole config. The status joins these flags: present "
            "or absent (the working copy exists or not), alias or "
            "alias-missing (the command is installed or not), ignored. "
            "Reads only."
        ),
        epilog=examples(
            "pkgmgr list --all",
            "pkgmgr list --all --status absent",
            "pkgmgr list --string infinito --description",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_identifier_arguments(list_parser)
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
