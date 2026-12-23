from __future__ import annotations

import argparse

from .common import SortedSubParsersAction, add_identifier_arguments

FAILS = "It goes on after a failure and then exits with code 1."
ASKS = (
    "Everybody who can change a repository can change its MIRRORS file, so an address "
    "that only this file names, or that replaces a mirror of your config, is used "
    "after a yes."
)


def _add_merge_parser(mirror_subparsers: argparse._SubParsersAction) -> None:
    mirror_merge = mirror_subparsers.add_parser(
        "merge",
        help="Merge mirrors between config and MIRRORS file (example: pkgmgr mirror merge config file --all)",
        description=(
            "Add the mirrors of SOURCE to TARGET. The source wins on the same name, "
            "but a line of the MIRRORS file that is no git address never replaces a "
            "git mirror of the config. A target that already has every mirror is "
            "not written, and a repository without a checkout gets no MIRRORS file. "
            f"{FAILS}"
        ),
    )
    mirror_merge.add_argument(
        "source", choices=["config", "file"], help="Source of mirrors."
    )
    mirror_merge.add_argument(
        "target", choices=["config", "file"], help="Target of mirrors."
    )
    add_identifier_arguments(mirror_merge)
    mirror_merge.add_argument(
        "--config-path",
        help="Path to the user config file to update. If omitted, the global config path is used.",
    )


def _add_provider_parsers(mirror_subparsers: argparse._SubParsersAction) -> None:
    mirror_provision = mirror_subparsers.add_parser(
        "provision",
        help="Provision remote repositories via provider APIs (create missing repos).",
        description=(
            "Create every git mirror that does not exist yet, private unless --public "
            "is given or the config entry says 'private: false', then check that all "
            f"answer. {ASKS} {FAILS}"
        ),
    )
    mirror_provision.add_argument(
        "--public",
        action="store_true",
        help="After ensuring repos exist, enforce public visibility on the remote provider.",
    )
    add_identifier_arguments(mirror_provision)

    mirror_visibility = mirror_subparsers.add_parser(
        "visibility",
        help="Set visibility (public/private) for all remote git mirrors via provider APIs.",
        description=(
            "Make the repository behind every git mirror private or public. "
            f"{ASKS} {FAILS}"
        ),
    )
    mirror_visibility.add_argument(
        "visibility",
        choices=["private", "public"],
        help="Target visibility for all git mirrors.",
    )
    add_identifier_arguments(mirror_visibility)


def add_mirror_subparsers(subparsers: argparse._SubParsersAction) -> None:
    mirror_parser = subparsers.add_parser(
        "mirror",
        help="Mirror-related utilities (list, diff, merge, setup, check, provision, visibility)",
    )
    mirror_subparsers = mirror_parser.add_subparsers(
        dest="subcommand",
        metavar="SUBCOMMAND",
        required=True,
        action=SortedSubParsersAction,
    )

    mirror_list = mirror_subparsers.add_parser(
        "list", help="List configured mirrors for repositories"
    )
    add_identifier_arguments(mirror_list)
    mirror_list.add_argument(
        "--source",
        choices=["config", "file", "all"],
        default="all",
        help="Which mirror source to show.",
    )

    mirror_diff = mirror_subparsers.add_parser(
        "diff", help="Show differences between config mirrors and MIRRORS file"
    )
    add_identifier_arguments(mirror_diff)

    _add_merge_parser(mirror_subparsers)

    mirror_setup = mirror_subparsers.add_parser(
        "setup",
        help="Configure local Git remotes and push URLs (origin, pushurl list).",
        description=(
            "Let the remote 'origin' of the checkout fetch from the primary mirror "
            "and push to it and to every other git mirror, and to nothing else. The "
            "primary one is the mirror named 'origin', else the first of the MIRRORS "
            f"file, else the first of the config. {ASKS} {FAILS}"
        ),
    )
    add_identifier_arguments(mirror_setup)

    mirror_check = mirror_subparsers.add_parser(
        "check",
        help="Check remote mirror reachability (git ls-remote). Read-only.",
        description=(
            "Ask every git mirror for its refs (git ls-remote), without changing "
            "anything. A mirror that does not answer is a failure. --preview "
            f"connects to none. {ASKS} {FAILS}"
        ),
    )
    add_identifier_arguments(mirror_check)

    _add_provider_parsers(mirror_subparsers)
