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
            "Omit when `--retry` or `--finish` is set."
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
            "After the release is published, merge the current branch into the "
            "main branch and delete it here and on origin, if it is not "
            "main/master. This is asked first; without a yes the release stays "
            "done, the branch stays, and the exit code is 1."
        ),
    )

    release_parser.add_argument(
        "-f",
        "--force",
        action="store_true",
        help=(
            "Run the release directly, without the interactive preview and its "
            "prompt; also answers the question of --close with yes."
        ),
    )

    release_parser.add_argument(
        "--no-publish",
        action="store_true",
        help="Do not run publish automatically after a successful release.",
    )


def _add_stage_arguments(release_parser: argparse.ArgumentParser) -> None:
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
            "Re-deploy the existing HEAD release without re-tagging or "
            "modifying any files: re-push the existing version tag, "
            "re-align the floating `latest` tag, and (unless --no-publish) "
            "re-run publish. Use this to recover from a release whose "
            "post-tag push or PyPI upload failed mid-flight."
        ),
    )

    release_parser.add_argument(
        "--expect-tree",
        metavar="TREE",
        default=None,
        help=(
            "Refuse to release unless HEAD's tree (git rev-parse HEAD^{tree}) "
            "equals this full sha after the pull and before any file is "
            "written; with --retry, before anything is pushed. With --finish it "
            "is the tree of the commit that gets the tag."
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
    _add_stage_arguments(release_parser)
