from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples

from .common import add_identifier_arguments


def add_version_flags(parser: argparse.ArgumentParser) -> None:
    """
    Args:
        parser: the top-level pkgmgr parser that gets --version and --json.
    """
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print the version of the running pkgmgr and exit; reads no config.",
    )
    parser.add_argument(
        "--json",
        dest="version_json",
        action="store_true",
        help='With --version: print {"version": ..., "features": [...]}.',
    )


def add_version_subparser(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``version``.
    """
    version_parser = subparsers.add_parser(
        "version",
        help=(
            "Print the versions each selected repository declares and has "
            "installed. Reads only."
        ),
        description=(
            "For each selected repository print the latest version tag in "
            "git, the version installed in the Python environment and in "
            "the Nix profile, and the version in pyproject.toml, flake.nix, "
            "PKGBUILD, debian/changelog, the RPM spec and the Ansible "
            "Galaxy metadata. Warn when the tag and pyproject.toml differ. "
            "Without a selection and outside every repository, print only "
            "the version of pkgmgr itself, as `pkgmgr --version` does. An "
            "identifier that matches no repository or several is an error with "
            "exit code 2, a filter that matches nothing one with exit code 1."
        ),
        epilog=examples(
            "pkgmgr version",
            "pkgmgr version mytool",
            "pkgmgr version --all",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_identifier_arguments(version_parser)
    version_parser.add_argument(
        "--json",
        action="store_true",
        help=(
            "Print the version of pkgmgr itself as "
            '{"version": ..., "features": [...]} and ignore the selection.'
        ),
    )
