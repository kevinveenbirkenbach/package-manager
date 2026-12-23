from __future__ import annotations

import argparse

from .common import add_identifier_arguments


def add_list_subparser(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Register the list command.
    """
    list_parser = subparsers.add_parser(
        "list",
        help="List all repositories with details and status",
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
            "Filter repositories by status (case insensitive). "
            "Use /regex/ for regular expressions."
        ),
    )
    list_parser.add_argument(
        "--description",
        action="store_true",
        help=(
            "Show an additional detailed section per repository "
            "(description, homepage, tags, categories, paths)."
        ),
    )
