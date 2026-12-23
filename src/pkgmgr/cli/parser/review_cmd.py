from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples


def _positive_int(value: str) -> int:
    """
    Args:
        value: the text given for --max-file-lines.

    Returns:
        The number, when it is 1 or more.

    Raises:
        argparse.ArgumentTypeError: the number is below 1.
    """
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError(f"must be a positive integer, got {value}")
    return number


def add_review_subparser(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``review``.
    """
    parser = subparsers.add_parser(
        "review",
        help=(
            "Write the uncommitted changes of the current working copy as "
            "one HTML page to --out; replaces that file."
        ),
        description=(
            "Write a self-contained HTML page showing the staged, unstaged and "
            "untracked changes of the current git working copy (plus the commits "
            "of REF..HEAD with --base) and print its file:// URL. Run it "
            "inside the working copy; it takes no identifier. The working "
            "copy itself is only read."
        ),
        epilog=examples(
            "pkgmgr review --out /tmp/review.html --max-file-lines 400",
            "pkgmgr review --out /tmp/review.html --max-file-lines 400 "
            "--base origin/main",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    parser.add_argument(
        "--out",
        required=True,
        metavar="FILE",
        help="Write the HTML page to FILE; parent directories are created.",
    )
    parser.add_argument(
        "--max-file-lines",
        required=True,
        type=_positive_int,
        metavar="N",
        help="Show at most N diff lines per file and summarise the rest.",
    )
    parser.add_argument(
        "--base",
        metavar="REF",
        help=(
            "Add a Commits section for REF..HEAD. REF is a local or "
            "remote-tracking branch, no tag and no commit. Without it there is "
            "no Commits section."
        ),
    )
    parser.add_argument(
        "--note",
        action="append",
        default=[],
        metavar="FILE",
        help="Show FILE verbatim in a panel at the top; repeatable.",
    )
