from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import add_command, examples
from pkgmgr.cli.parser.common import (
    add_identifier_arguments,
    add_install_update_arguments,
    add_jobs_argument,
)


def _add_install_parser(subparsers: argparse._SubParsersAction) -> None:
    install_parser = add_command(
        subparsers,
        "install",
        "Clone each selected repository when it is missing, install it and link "
        "its command. --preview prints the steps.",
        description=(
            "Clone each selected repository when its directory is missing, compare "
            "it with the `verified` entry of its config, install it and link its "
            "command. These are tried in this order until one does not fail: "
            "Makefile, Arch PKGBUILD, Debian control, RPM spec, Nix flake, Python. "
            "A Makefile without an install target ends the search, and nothing is "
            "installed. The distribution packages are installed with sudo.\n\n"
            "A repository that fails does not stop the others; pkgmgr then exits "
            "with 1. --preview changes nothing, but it can show the steps of an "
            "installer only for a repository that is cloned."
        ),
        epilog=examples(
            "pkgmgr install mytool --preview",
            "pkgmgr install mytool",
            "pkgmgr install --all",
        ),
    )
    add_install_update_arguments(install_parser)
    install_parser.add_argument(
        "--update",
        action="store_true",
        help="Run the installers again although the command is installed already.",
    )


def _add_update_parser(subparsers: argparse._SubParsersAction) -> None:
    update_parser = add_command(
        subparsers,
        "update",
        "Pull each selected repository and install it again; clones one that is "
        "missing. --preview prints the steps.",
        description=(
            "Pull each selected repository and install it again. One that is not on "
            "disk yet is cloned, so --all also clones what is missing of the "
            "default list. A repository that fails does not stop the others; "
            "pkgmgr then exits with 1. Several are updated at the same time; "
            "their output is not mixed, and it has the same order in every run. "
            "Use --jobs 1 when the `make install` of a repository starts pkgmgr "
            "itself."
        ),
        epilog=examples(
            "pkgmgr update mytool --preview",
            "pkgmgr update mytool",
            "pkgmgr update --all --system",
        ),
    )
    add_install_update_arguments(update_parser)
    add_jobs_argument(update_parser, "update")
    update_parser.add_argument(
        "--system",
        dest="system",
        action="store_true",
        help=(
            "Afterwards upgrade all packages of the operating system, with sudo "
            "and without a question. Runs only when every repository succeeded or "
            "--silent is given."
        ),
    )


def _add_deinstall_parser(subparsers: argparse._SubParsersAction) -> None:
    deinstall_parser = add_command(
        subparsers,
        "deinstall",
        "Remove the command links of each selected repository and run `make "
        "deinstall`, after a question. Takes --preview.",
        description=(
            "Ask once per repository, then remove the command links that install "
            "created for its name and its alias, and run 'make deinstall' in its "
            "directory if its makefile has that target or may have it. Any answer "
            "but y or yes skips the repository and ends with exit code 1. The "
            "directory itself stays. With --preview the question is asked too, and "
            "nothing is changed after it."
        ),
        epilog=examples("pkgmgr deinstall mytool --preview", "pkgmgr deinstall mytool"),
    )
    add_identifier_arguments(deinstall_parser)


def _add_delete_parser(subparsers: argparse._SubParsersAction) -> None:
    delete_parser = add_command(
        subparsers,
        "delete",
        "Delete the whole directory of each selected repository from disk, after "
        "a question. --list only names the directories.",
        description=(
            "Ask once per repository, then delete its whole working copy from disk: "
            "every file in the directory, the git history and what git ignores. The "
            "remote is not touched. A repository is refused when it may hold work "
            "that exists nowhere else: changed or untracked files, a stash, commits "
            "or git notes that were on no remote at the last fetch, linked "
            "worktrees, submodules, ignored files that look like secrets, a mounted "
            "directory, or a rebase, merge or bisect that is not finished. It does "
            "not notice a commit that only a local tag holds, nor another clone "
            "that borrows its git objects (git clone --shared or --reference). Save "
            "what you need first, or remove the directory by hand. Any answer but y "
            "or yes skips the repository and ends with exit code 1. With --preview "
            "the question is asked too, and nothing is deleted after it."
        ),
        epilog=examples("pkgmgr delete mytool --list", "pkgmgr delete mytool"),
    )
    delete_parser.add_argument(
        "--all",
        action="store_true",
        help=(
            "Delete every repository in the config that is not marked as ignored, "
            "each after its own question."
        ),
    )
    delete_parser.add_argument(
        "--list",
        action="store_true",
        help="Print which directories would be deleted, then stop. Asks nothing.",
    )
    add_identifier_arguments(delete_parser)


def add_install_update_subparsers(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Register install / update / deinstall / delete commands.
    """
    _add_install_parser(subparsers)
    _add_update_parser(subparsers)
    _add_deinstall_parser(subparsers)
    _add_delete_parser(subparsers)
