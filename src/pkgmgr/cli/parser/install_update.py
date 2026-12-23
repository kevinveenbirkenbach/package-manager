import argparse

from pkgmgr.cli.parser.common import (
    add_identifier_arguments,
    add_install_update_arguments,
)


def _add_delete_parser(subparsers: argparse._SubParsersAction) -> None:
    delete_parser = subparsers.add_parser(
        "delete",
        help="Delete the whole working copy (directory) of repository/repositories",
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
            "skips the repository and ends with exit code 1."
        ),
    )
    delete_parser.add_argument(
        "--all",
        action="store_true",
        help="Delete every repository in the config, each after its own question.",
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

    install_parser = subparsers.add_parser(
        "install",
        help="Setup repository/repositories alias links to executables",
    )
    add_install_update_arguments(install_parser)
    install_parser.add_argument(
        "--update",
        action="store_true",
        help="Force re-run installers (upgrade/refresh) even if the CLI layer is already loaded",
    )

    update_parser = subparsers.add_parser(
        "update",
        help="Update (pull + install) repository/repositories",
    )
    add_install_update_arguments(update_parser)
    update_parser.add_argument(
        "--system",
        dest="system",
        action="store_true",
        help="Include system update commands",
    )
    # No --update here: update implies force_update=True

    deinstall_parser = subparsers.add_parser(
        "deinstall",
        help="Remove command links of repository/repositories and run make deinstall",
        description=(
            "Ask once per repository, then remove the command links that install "
            "created for its name and its alias, and run 'make deinstall' in its "
            "directory if its makefile has that target or may have it. Any answer "
            "but y skips the repository and ends with exit code 1. The directory "
            "itself stays."
        ),
    )
    add_identifier_arguments(deinstall_parser)
    _add_delete_parser(subparsers)
