from __future__ import annotations

import argparse

from .common import add_identifier_arguments


def _add_version_arguments(release_parser: argparse.ArgumentParser) -> None:
    release_parser.add_argument(
        "release_type",
        nargs="?",
        choices=["major", "minor", "patch"],
        help=(
            "Type of version increment for the release (major, minor, patch). "
            "Omit when `--retry` is set."
        ),
    )

    release_parser.add_argument(
        "-m",
        "--message",
        default=None,
        help="Optional release message to add to the changelog and tag.",
    )


def _add_flow_arguments(release_parser: argparse.ArgumentParser) -> None:
    release_parser.add_argument(
        "--close",
        action="store_true",
        help=(
            "Close the current branch after a successful release in each "
            "repository, if it is not main/master."
        ),
    )

    release_parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help=(
            "Run the release directly, without the interactive preview and its prompt."
        ),
    )

    release_parser.add_argument(
        "--no-publish",
        action="store_true",
        help="Do not run publish automatically after a successful release.",
    )


def _add_safety_arguments(release_parser: argparse.ArgumentParser) -> None:
    release_parser.add_argument(
        "--expect-tree",
        metavar="TREE",
        default=None,
        help=(
            "Refuse to release unless HEAD's tree (git rev-parse HEAD^{tree}) "
            "equals this full sha after the pull and before any file is "
            "written; with --retry, before anything is pushed."
        ),
    )

    release_parser.add_argument(
        "--retry",
        action="store_true",
        help=(
            "Re-deploy the existing HEAD release without re-tagging or "
            "modifying any files: re-push the existing version tag, "
            "re-align the floating `latest` tag, and (unless --no-publish) "
            "re-run publish. Use this to recover from a release whose "
            "post-tag push or PyPI upload failed mid-flight."
        ),
    )


def add_release_subparser(
    subparsers: argparse._SubParsersAction,
) -> None:
    release_parser = subparsers.add_parser(
        "release",
        help=(
            "Create a release for repository/ies by incrementing version "
            "and updating the changelog."
        ),
    )
    _add_version_arguments(release_parser)
    add_identifier_arguments(release_parser)
    _add_flow_arguments(release_parser)
    _add_safety_arguments(release_parser)
