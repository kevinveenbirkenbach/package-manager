from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples


def add_code_scanning_subparser(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``code-scanning``.
    """
    parser = subparsers.add_parser(
        "code-scanning",
        help=(
            "Download the GitHub code scanning alerts of one repository "
            "into a new directory. Changes nothing on GitHub."
        ),
        description=(
            "Fetch all code scanning alerts (plus analysis metadata) for a "
            "repository via the gh CLI and write them, with a readable "
            "summary, into a timestamped directory. Defaults to the current "
            "repository and a new directory "
            "<repo>-code-scanner-<YYYYMMDDHHMMSS>-<random> that only you can "
            "open, in the temporary directory of the system or the one that "
            "TMPDIR names. Needs the gh CLI with a login that may read the "
            "alerts."
        ),
        epilog=examples(
            "pkgmgr code-scanning",
            "pkgmgr code-scanning --repo alice/mytool --state open",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    parser.add_argument(
        "--repo",
        default=None,
        help=(
            "Repository to read, as OWNER/REPO. Default: the GitHub "
            "repository of the current directory, as gh resolves it."
        ),
    )
    parser.add_argument(
        "--output",
        "-o",
        default=None,
        help=(
            "Directory to write to. Default: a new "
            "<repo>-code-scanner-<YYYYMMDDHHMMSS>-<random> in the temporary "
            "directory of the system, or in the one that TMPDIR names."
        ),
    )
    parser.add_argument(
        "--state",
        default=None,
        choices=["open", "closed", "dismissed", "fixed"],
        help="Download only the alerts in this state. Default: every state.",
    )
