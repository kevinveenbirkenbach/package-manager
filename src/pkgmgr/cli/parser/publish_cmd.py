from __future__ import annotations

import argparse

from .common import ExamplesHelpFormatter, add_identifier_arguments, examples


def add_publish_subparser(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``publish``.
    """
    parser = subparsers.add_parser(
        "publish",
        help=(
            "Build each selected repository and upload it to PyPI; "
            "--preview prints what would be uploaded."
        ),
        description=(
            "Publish the version tagged on HEAD. A repository is published "
            "when its MIRRORS file names a project page on pypi.org or "
            "test.pypi.org and HEAD carries a version tag such as v1.2.3; "
            "otherwise it is skipped with a note. pkgmgr builds with "
            "`python -m build` and uploads with twine, which both must be "
            "installed. PyPI never lets a version be uploaded twice, so an "
            "upload cannot be undone.\n\n"
            "The API token comes from the PKGMGR_PYPI_TOKEN environment "
            "variable or the keyring. Without one pkgmgr asks for it and "
            "stores the answer in the keyring."
        ),
        epilog=examples(
            "pkgmgr publish --preview",
            "pkgmgr publish mytool",
            "PKGMGR_PYPI_TOKEN=... pkgmgr publish mytool --non-interactive",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_identifier_arguments(parser)

    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help=(
            "Never ask for the token; fail when the environment and the "
            "keyring hold none. For CI."
        ),
    )
