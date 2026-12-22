from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence

from pkgmgr.cli.lazy import lazy

from .common import SortedSubParsersAction
from .version_cmd import add_version_flags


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


_REGISTRARS = (
    (("create",), _add_create_subparser),
    (
        ("install", "update", "deinstall", "delete"),
        lazy("pkgmgr.cli.parser.install_update", "add_install_update_subparsers"),
    ),
    (("config",), lazy("pkgmgr.cli.parser.config_cmd", "add_config_subparsers")),
    (
        ("path", "explore", "terminal", "code", "shell"),
        lazy("pkgmgr.cli.parser.navigation_cmd", "add_navigation_subparsers"),
    ),
    (
        ("workspace",),
        lazy("pkgmgr.cli.parser.navigation_cmd", "add_workspace_subparsers"),
    ),
    (("branch",), lazy("pkgmgr.cli.parser.branch_cmd", "add_branch_subparsers")),
    (("review",), lazy("pkgmgr.cli.parser.review_cmd", "add_review_subparser")),
    (("worktree",), lazy("pkgmgr.cli.parser.worktree_cmd", "add_worktree_subparsers")),
    (("gc",), lazy("pkgmgr.cli.parser.gc_cmd", "add_gc_subparser")),
    (("release",), lazy("pkgmgr.cli.parser.release_cmd", "add_release_subparser")),
    (("publish",), lazy("pkgmgr.cli.parser.publish_cmd", "add_publish_subparser")),
    (("version",), lazy("pkgmgr.cli.parser.version_cmd", "add_version_subparser")),
    (
        ("changelog",),
        lazy("pkgmgr.cli.parser.changelog_cmd", "add_changelog_subparser"),
    ),
    (("list",), lazy("pkgmgr.cli.parser.list_cmd", "add_list_subparser")),
    (("make",), lazy("pkgmgr.cli.parser.make_cmd", "add_make_subparsers")),
    (("mirror",), lazy("pkgmgr.cli.parser.mirror_cmd", "add_mirror_subparsers")),
    (("archive",), lazy("pkgmgr.cli.parser.archive_cmd", "add_archive_subparser")),
    (
        ("code-scanning",),
        lazy("pkgmgr.cli.parser.code_scanning_cmd", "add_code_scanning_subparser"),
    ),
    (("repo",), lazy("pkgmgr.cli.repo.parser", "add_repo_subparsers")),
    (
        ("credentials",),
        lazy("pkgmgr.cli.credentials.parser", "add_credentials_subparser"),
    ),
    (("actions",), lazy("pkgmgr.cli.github_actions.parser", "add_actions_subparsers")),
    (
        (
            *("pull", "push", "diff", "add", "show", "checkout", "clone", "reset"),
            *("revert", "rebase", "status", "commit", "start", "stop", "build"),
            *("up", "down", "exec", "ps", "restart"),
        ),
        lazy("pkgmgr.cli.proxy", "register_proxy_commands"),
    ),
)


def _needed_registrars(argv: Sequence[str]) -> list[Callable[..., None]]:
    """
    Args:
        argv: the arguments the parser is built for.

    Returns:
        The registrar of the command argv starts with, none for a bare
        --version, else all of them. An argument that starts with --= also gets
        all: Python before 3.13 reports it with the usage of the whole parser.
    """
    if {"--version"} <= set(argv) <= {"--version", "--json"}:
        return []
    whole = not argv or any(arg.startswith("--=") for arg in argv)
    command = None if whole else argv[0]
    named = [register for names, register in _REGISTRARS if command in names]
    return named or [register for _names, register in _REGISTRARS]


def create_parser(
    description_text: str, argv: Sequence[str] = ()
) -> argparse.ArgumentParser:
    """
    Args:
        description_text: the description in the top-level help.
        argv: the arguments to be parsed; a parser built for them knows only
            the command they start with, so its own usage text is incomplete.

    Returns:
        The pkgmgr parser, with every command when argv names none.
    """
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
    for register in _needed_registrars(argv):
        register(subparsers)
    return parser


__all__ = ["SortedSubParsersAction", "create_parser"]
