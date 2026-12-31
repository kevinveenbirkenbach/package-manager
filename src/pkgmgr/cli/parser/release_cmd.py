from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples

from .common import add_identifier_arguments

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
    "at once. --prepare never asks, and --retry asks only before --close "
    "closes the branch; --preview shows their steps. "
    "Tracked changes that are not committed stop the release. "
    "Without an identifier the release runs in the working copy that "
    "holds the current directory, also when that is a worktree.\n\n"
    "Where the main branch changes only through pull requests, release in "
    "two steps: --prepare on the branch of the pull request, --finish on "
    "the main branch after the merge.\n\n"
    "Where the folder docs/changelog/ exists, CHANGELOG.md keeps the newest "
    "seven releases, and each older one moves into a file of its own there, in "
    "the same commit. The text of a release then needs one sentence, groups "
    "with an emoji such as Added and Fixed, and the people who made it. pkgmgr "
    "names each line that differs, says what to write there and changes "
    "nothing.\n\n"
    "The release type comes before the identifiers, also with --retry and "
    "--finish."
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
            "Which part of the version to raise. Required, except with "
            "--retry and --finish, which ignore it. Before an identifier it "
            "has to be there with them as well."
        ),
    )

    release_parser.add_argument(
        "-m",
        "--message",
        default=None,
        help=(
            "Text of the changelog entry and of the tag. Without it pkgmgr "
            "opens $EDITOR, or nano, for the entry in a terminal, and "
            "writes `Release X.Y.Z` without one. Where docs/changelog/ exists, "
            "a text is needed and has the form described above."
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
            "After the release is published, merge the branch into main, or "
            "master when there is no main, push that and delete the branch "
            "here and on origin. Asks once before it does so. Without a yes, "
            "or without a terminal, the release stays done, the branch stays, "
            "and the exit code is 1. Does nothing on main or master."
        ),
    )

    release_parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help=(
            "Release at once, without the dry run and its question. Also "
            "answers the question of --close with yes."
        ),
    )

    release_parser.add_argument(
        "--no-publish",
        action="store_true",
        help="Skip `pkgmgr publish` after the release.",
    )


def _add_stage_arguments(release_parser: argparse.ArgumentParser) -> None:
    """
    Args:
        release_parser: the ``release`` parser that gets --prepare, --finish
            and --retry, of which one can be given.
    """
    stage = release_parser.add_mutually_exclusive_group()
    stage.add_argument(
        "--prepare",
        action="store_true",
        help=(
            "Only write the next version and its changelog entry into the files "
            "and stage them, so that they reach the main branch through a pull "
            "request. Commits, tags and pushes nothing."
        ),
    )

    stage.add_argument(
        "--finish",
        action="store_true",
        help=(
            "Release a prepared version after its merge: run it on the main "
            "branch. It puts the version tag on the merged commit, pushes only "
            "that tag to a server that has the main branch already, and "
            "publishes (unless --no-publish). Version and text come from "
            "CHANGELOG.md."
        ),
    )

    stage.add_argument(
        "--retry",
        action="store_true",
        help=(
            "Finish a release whose push or upload failed: push the "
            "branch and the version tag on HEAD again, move `latest`, "
            "run publish unless --no-publish, and close the branch with "
            "--close. Changes no file and creates no version tag."
        ),
    )


def _add_expected_arguments(release_parser: argparse.ArgumentParser) -> None:
    """
    Args:
        release_parser: the ``release`` parser that gets --release and
            --expect-tree, which say what is to be released.
    """
    release_parser.add_argument(
        "--release",
        dest="version_tag",
        metavar="TAG",
        default="",
        help=(
            "With --retry: release this version tag of HEAD, such as v1.2.3. "
            "Without it the version that CHANGELOG.md names first counts, or the "
            "highest tag when HEAD does not have that one."
        ),
    )

    release_parser.add_argument(
        "--expect-tree",
        metavar="TREE",
        default=None,
        help=(
            "Refuse to release unless the tree of HEAD (git rev-parse "
            "HEAD^{tree}) equals this full sha after the pull and before "
            "any file is written; with --retry, before anything is pushed. "
            "With --finish it is the tree of the commit that gets the tag."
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
            "pkgmgr release minor --prepare",
            "pkgmgr release --finish",
            "pkgmgr release --retry",
            "pkgmgr release patch mytool --retry",
            "pkgmgr release --retry --release v1.2.3",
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
    _add_stage_arguments(release_parser)
    _add_expected_arguments(release_parser)
