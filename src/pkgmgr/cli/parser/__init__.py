from __future__ import annotations

import argparse

from pkgmgr.cli.credentials import add_credentials_subparser
from pkgmgr.cli.github_actions import add_actions_subparsers
from pkgmgr.cli.proxy import register_proxy_commands
from pkgmgr.cli.repo import add_repo_subparsers

from .archive_cmd import add_archive_subparser
from .branch_cmd import add_branch_subparsers
from .changelog_cmd import add_changelog_subparser
from .code_scanning_cmd import add_code_scanning_subparser
from .common import SortedSubParsersAction
from .config_cmd import add_config_subparsers
from .gc_cmd import add_gc_subparser
from .install_update import add_install_update_subparsers
from .list_cmd import add_list_subparser
from .make_cmd import add_make_subparsers
from .mirror_cmd import add_mirror_subparsers
from .navigation_cmd import add_navigation_subparsers, add_workspace_subparsers
from .publish_cmd import add_publish_subparser
from .release_cmd import add_release_subparser
from .review_cmd import add_review_subparser
from .version_cmd import add_version_flags, add_version_subparser
from .worktree_cmd import add_worktree_subparsers

_REGISTRARS = (
    add_install_update_subparsers,
    add_config_subparsers,
    add_navigation_subparsers,
    add_workspace_subparsers,
    add_branch_subparsers,
    add_review_subparser,
    add_worktree_subparsers,
    add_gc_subparser,
    add_release_subparser,
    add_publish_subparser,
    add_version_subparser,
    add_changelog_subparser,
    add_list_subparser,
    add_make_subparsers,
    add_mirror_subparsers,
    add_archive_subparser,
    add_code_scanning_subparser,
    add_repo_subparsers,
    add_credentials_subparser,
    add_actions_subparsers,
    register_proxy_commands,
)


def create_parser(description_text: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=description_text,
        formatter_class=argparse.RawTextHelpFormatter,
    )
    add_version_flags(parser)

    subparsers = parser.add_subparsers(
        dest="command",
        help="Subcommands",
        action=SortedSubParsersAction,
    )
    _add_create_subparser(subparsers)
    for register in _REGISTRARS:
        register(subparsers)
    return parser


def _add_create_subparser(subparsers) -> None:
    p_create = subparsers.add_parser(
        "create",
        help="Create a new repository (scaffold + config).",
    )
    p_create.add_argument(
        "identifiers",
        nargs="+",
        help="Repository identifier(s): URL or 'provider(:port)/owner/repo'.",
    )
    p_create.add_argument(
        "--remote",
        action="store_true",
        help="Also push an initial commit to the remote (main/master).",
    )
    p_create.add_argument(
        "--preview",
        action="store_true",
        help="Print actions without writing files or executing commands.",
    )


__all__ = ["SortedSubParsersAction", "create_parser"]
