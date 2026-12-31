from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples

from .common import add_identifier_arguments


def _add_publish_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--release",
        dest="version_tag",
        metavar="TAG",
        default="",
        help=(
            "Publish this version tag of HEAD, such as v1.2.3, instead of the "
            "highest one. A repository whose HEAD does not have it fails."
        ),
    )
    parser.add_argument(
        "--non-interactive",
        action="store_true",
        help=(
            "Never ask for the token; fail when the environment and the "
            "keyring hold none. For CI."
        ),
    )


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
            "otherwise it is skipped with a note. pkgmgr builds the tagged "
            "commit in a fresh copy with `python -m build`, so a change that "
            "is not committed never gets into the package, and uploads with "
            "twine; both must be installed. PyPI never lets a version be "
            "uploaded twice, so an upload cannot be undone. A failure stops "
            "only its own repository; the exit code is then 1.\n\n"
            "The API token comes from the PKGMGR_PYPI_TOKEN environment "
            "variable, for test.pypi.org from PKGMGR_PYPI_TOKEN_TEST_PYPI_ORG, "
            "or from the keyring. Without one pkgmgr asks for it and stores "
            "the answer in the keyring."
        ),
        epilog=examples(
            "pkgmgr publish --preview",
            "pkgmgr publish mytool",
            "pkgmgr publish mytool --release v1.2.3",
            "PKGMGR_PYPI_TOKEN=... pkgmgr publish mytool --non-interactive",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_identifier_arguments(parser)
    _add_publish_options(parser)
