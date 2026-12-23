from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples

from .common import add_identifier_arguments


def add_changelog_subparser(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``changelog``.
    """
    changelog_parser = subparsers.add_parser(
        "changelog",
        help=(
            "Print the commits between two version tags of each selected "
            "repository. Reads only."
        ),
        description=(
            "Print the commits of a range from the git history, without "
            "merge commits. The default range is the last release: from "
            "the version tag before the latest to the latest. Commits "
            "after the latest tag are not shown; ask for them with a range "
            "that ends at HEAD. This command reads git and never touches "
            "CHANGELOG.md.\n\n"
            "The first word after `changelog` is always the range. To name "
            'a repository, give a range first: an empty one, "", stands '
            "for the default."
        ),
        epilog=examples(
            "pkgmgr changelog",
            "pkgmgr changelog v1.2.3",
            "pkgmgr changelog v1.2.3..HEAD",
            'pkgmgr changelog "" mytool',
            "pkgmgr changelog --all",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    changelog_parser.add_argument(
        "range",
        nargs="?",
        default="",
        help=(
            "A version tag such as v1.2.3, for the commits since the "
            "version tag before it, or FROM..TO with any two git refs. A "
            "word that is neither prints the whole history. Default: the "
            "last two version tags."
        ),
    )
    add_identifier_arguments(changelog_parser)
