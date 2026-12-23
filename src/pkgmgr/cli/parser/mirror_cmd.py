from __future__ import annotations

import argparse

from .common import ExamplesHelpFormatter, add_identifier_arguments, examples

MIRROR_DESCRIPTION = (
    "A repository has mirrors: named URLs it is pushed to or published at. "
    "They come from two places, the `mirrors` key of its config entry and "
    "the MIRRORS file in its directory. Git URLs become the remote origin "
    "and its push URLs; other URLs, such as a PyPI project page, tell "
    "`pkgmgr publish` where to upload."
)

TOKEN_SOURCES = (
    "Needs an API token for the provider. pkgmgr reads it from a "
    "PKGMGR_*_TOKEN environment variable, the gh CLI or the keyring, and "
    "asks for it otherwise."
)
DRY_RUN_TOKEN = (
    " A dry run changes nothing at the provider, but it looks up the token "
    "in the same way and can ask for it and store it in the keyring."
)


def _add_readers(mirror_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        mirror_subparsers: the subparsers of ``mirror`` that get the
            read-only subcommands list, diff and check.
    """
    mirror_list = mirror_subparsers.add_parser(
        "list",
        help="Print the mirrors of each selected repository. Reads only.",
        description=(
            "Print the mirrors of each selected repository by name and URL: "
            "those of the config, those of the MIRRORS file, and the result "
            "pkgmgr uses. Reads only."
        ),
        epilog=examples(
            "pkgmgr mirror list",
            "pkgmgr mirror list --all --source file",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_identifier_arguments(mirror_list)
    mirror_list.add_argument(
        "--source",
        choices=["config", "file", "all"],
        default="all",
        help=(
            "Print the mirrors of the config, of the MIRRORS file, or both "
            "with the resolved result. Default: all."
        ),
    )

    mirror_diff = mirror_subparsers.add_parser(
        "diff",
        help=(
            "Print how the mirrors of the config and of the MIRRORS file "
            "differ. Reads only."
        ),
        description=(
            "Print, for each selected repository, the mirrors that only the "
            "config has, those that only the MIRRORS file has, and those "
            "whose URL differs. Reads only. `pkgmgr mirror merge` brings the "
            "two in line."
        ),
    )
    add_identifier_arguments(mirror_diff)

    mirror_check = mirror_subparsers.add_parser(
        "check",
        help=("Test with `git ls-remote` whether each git mirror answers. Reads only."),
        description=(
            "Run `git ls-remote` against every git mirror of each selected "
            "repository and print OK or WARN with the reason. Needs network "
            "access and, for private mirrors, your git credentials. Changes "
            "nothing, with or without --preview."
        ),
    )
    add_identifier_arguments(mirror_check)


def _add_merge(mirror_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        mirror_subparsers: the subparsers of ``mirror`` that get ``merge``.
    """
    mirror_merge = mirror_subparsers.add_parser(
        "merge",
        help=(
            "Copy the mirrors of the config into the MIRRORS file, or the "
            "other way; --preview prints the result."
        ),
        description=(
            "Write the mirrors of SOURCE into TARGET. Mirrors that only "
            "TARGET has are kept; for a name both have, SOURCE wins. With "
            "the target file the MIRRORS file of each repository is "
            "rewritten, with the target config the user config."
        ),
        epilog=examples(
            "pkgmgr mirror merge config file --all --preview",
            "pkgmgr mirror merge file config mytool",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    mirror_merge.add_argument(
        "source",
        choices=["config", "file"],
        help="Where the mirrors are read from.",
    )
    mirror_merge.add_argument(
        "target",
        choices=["config", "file"],
        help="Where they are written to. Must differ from the source.",
    )
    add_identifier_arguments(mirror_merge)
    mirror_merge.add_argument(
        "--config-path",
        help=(
            "User config file to write for the target config. Default: "
            "~/.config/pkgmgr/config.yaml."
        ),
    )


def _add_setup(mirror_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        mirror_subparsers: the subparsers of ``mirror`` that get setup.
    """
    mirror_setup = mirror_subparsers.add_parser(
        "setup",
        help=(
            "Set the remote origin and its push URLs in each working copy "
            "from the mirrors; --preview prints the git commands."
        ),
        description=(
            "Change the git config of each selected working copy: origin "
            "gets the primary git mirror as URL and every git mirror as "
            "push URL, so one push reaches all of them. Contacts no "
            "remote."
        ),
        epilog=examples(
            "pkgmgr mirror setup --preview",
            "pkgmgr mirror setup --all",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_identifier_arguments(mirror_setup)


def _add_provision(mirror_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        mirror_subparsers: the subparsers of ``mirror`` that get provision.
    """
    mirror_provision = mirror_subparsers.add_parser(
        "provision",
        help=(
            "Create the repositories that are missing at the git mirrors "
            "through the provider APIs; --preview lists the mirrors and "
            "creates nothing."
        ),
        description=(
            "For every git mirror of each selected repository, create the "
            "remote repository when it does not exist, then test that it "
            "answers. A new repository is private unless its config entry "
            "sets private: false. " + TOKEN_SOURCES + DRY_RUN_TOKEN
        ),
        epilog=examples(
            "pkgmgr mirror provision mytool --preview",
            "pkgmgr mirror provision mytool --public",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    mirror_provision.add_argument(
        "--public",
        action="store_true",
        help=(
            "Create missing repositories as public and make every git "
            "mirror public, also one that exists and is private."
        ),
    )
    add_identifier_arguments(mirror_provision)


def _add_visibility(mirror_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        mirror_subparsers: the subparsers of ``mirror`` that get visibility.
    """
    mirror_visibility = mirror_subparsers.add_parser(
        "visibility",
        help=(
            "Make every git mirror of each selected repository private or "
            "public through the provider APIs; --preview lists the "
            "mirrors and changes none."
        ),
        description=(
            "Set the visibility of the remote repository behind every git "
            "mirror. Making a repository public publishes its whole "
            "history. " + TOKEN_SOURCES + DRY_RUN_TOKEN
        ),
        epilog=examples(
            "pkgmgr mirror visibility private mytool --preview",
            "pkgmgr mirror visibility public mytool",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    mirror_visibility.add_argument(
        "visibility",
        choices=["private", "public"],
        help="The visibility to set on every git mirror.",
    )
    add_identifier_arguments(mirror_visibility)


def add_mirror_subparsers(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``mirror``.
    """
    mirror_parser = subparsers.add_parser(
        "mirror",
        help=(
            "Show, compare and set up the mirrors a repository is pushed "
            "to: list, diff, merge, setup, check, provision, visibility."
        ),
        description=MIRROR_DESCRIPTION,
    )
    mirror_subparsers = mirror_parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
    )

    _add_readers(mirror_subparsers)
    _add_merge(mirror_subparsers)
    _add_setup(mirror_subparsers)
    _add_provision(mirror_subparsers)
    _add_visibility(mirror_subparsers)
