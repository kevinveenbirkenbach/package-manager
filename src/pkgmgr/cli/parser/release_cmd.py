from __future__ import annotations

import argparse

from .common import ExamplesHelpFormatter, add_identifier_arguments, examples

RELEASE_DESCRIPTION = (
    "Release each selected repository from the branch that is checked "
    "out. pkgmgr pulls, raises the version in pyproject.toml, flake.nix, "
    "Cargo.toml, PKGBUILD, the RPM spec and debian/changelog where they "
    "exist, adds an entry to CHANGELOG.md, commits, creates the tag "
    "vX.Y.Z, and pushes the branch and the tag to every push URL. It "
    "then moves the tag `latest` to the release with a forced push, when "
    "the release is the highest version, and runs `pkgmgr publish`.\n\n"
    "In a terminal pkgmgr first prints a dry run and asks before it "
    "does the release. Without a terminal, or with --force, it releases "
    "at once. Tracked changes that are not committed stop the release. "
    "Without an identifier the release runs in the working copy that "
    "holds the current directory, also when that is a worktree.\n\n"
    "The release type comes before the identifiers, also with --retry."
)


def _add_version_arguments(release_parser: argparse.ArgumentParser) -> None:
    """
    Args:
        release_parser: the ``release`` parser that gets the release type
            and the message.
    """
    release_parser.add_argument(
        "release_type",
        nargs="?",
        choices=["major", "minor", "patch"],
        help=(
            "Which part of the version to raise. Required, unless --retry "
            "is given without an identifier; with --retry it is ignored."
        ),
    )

    release_parser.add_argument(
        "-m",
        "--message",
        default=None,
        help=(
            "Text of the changelog entry and of the tag. Without it pkgmgr "
            "opens $EDITOR, or nano, for the entry in a terminal, and "
            "writes `Release X.Y.Z` without one."
        ),
    )


def _add_flow_arguments(release_parser: argparse.ArgumentParser) -> None:
    """
    Args:
        release_parser: the ``release`` parser that gets --close, --force
            and --no-publish.
    """
    release_parser.add_argument(
        "--close",
        action="store_true",
        help=(
            "After the release, merge the branch into main, or master "
            "when there is no main, push it and delete the branch locally "
            "and on origin. Asks before it does so; without a terminal "
            "the branch is kept. Does nothing on main or master."
        ),
    )

    release_parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help=(
            "Release at once, without the dry run and its question. "
            "Under --close it skips the first of the two questions about "
            "the branch."
        ),
    )

    release_parser.add_argument(
        "--no-publish",
        action="store_true",
        help="Skip `pkgmgr publish` after the release.",
    )


def _add_safety_arguments(release_parser: argparse.ArgumentParser) -> None:
    """
    Args:
        release_parser: the ``release`` parser that gets --expect-tree and
            --retry.
    """
    release_parser.add_argument(
        "--expect-tree",
        metavar="TREE",
        default=None,
        help=(
            "Refuse to release unless the tree of HEAD (git rev-parse "
            "HEAD^{tree}) equals this full sha after the pull and before "
            "any file is written; with --retry, before anything is pushed."
        ),
    )

    release_parser.add_argument(
        "--retry",
        action="store_true",
        help=(
            "Finish a release whose push or upload failed: push the "
            "branch and the version tag on HEAD again, move `latest`, and "
            "run publish unless --no-publish. Changes no file and creates "
            "no tag."
        ),
    )


def add_release_subparser(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``release``.
    """
    release_parser = subparsers.add_parser(
        "release",
        help=(
            "Raise the version, commit, tag, push and publish each "
            "selected repository; --preview prints every step."
        ),
        description=RELEASE_DESCRIPTION,
        epilog=examples(
            "pkgmgr release patch --preview",
            'pkgmgr release minor -m "Add the export command"',
            "pkgmgr release patch mytool --no-publish",
            "pkgmgr release --retry",
            "pkgmgr release patch mytool --retry",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    _add_version_arguments(release_parser)
    release_parser.add_argument(
        "--list",
        action="store_true",
        help="Print the selected repositories and stop; release nothing.",
    )
    add_identifier_arguments(release_parser)
    _add_flow_arguments(release_parser)
    _add_safety_arguments(release_parser)
