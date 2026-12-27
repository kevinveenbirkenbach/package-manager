from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence

from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples
from pkgmgr.core.lazy import lazy

from .common import DiscreetParser, SortedSubParsersAction
from .version_cmd import add_version_flags


def _add_create_subparser(subparsers) -> None:
    p_create = subparsers.add_parser(
        "create",
        help=(
            "Create a new repository from the template and add it to the "
            "user config; --preview prints the steps."
        ),
        description=(
            "Create a repository under <directories.repositories>/"
            "<provider>/<account>/<repository>: add its entry to the user "
            "config, render the default template, run git init with the "
            "branch main, make the first commit, write a MIRRORS file and "
            "set the origin remote. The MIRRORS file also names the PyPI "
            "project of the repository, so `pkgmgr release` later uploads "
            "there unless that line is removed. A target directory that "
            "already holds files is refused. An interrupted create is "
            "resumed when the same command runs again."
        ),
        epilog=examples(
            "pkgmgr create github.com/alice/mytool --preview",
            "pkgmgr create github.com/alice/mytool",
            "pkgmgr create git@github.com:alice/mytool.git --remote",
        ),
    )
    p_create.add_argument(
        "identifiers",
        nargs="+",
        help=(
            "The new repository as provider/account/repository, "
            "provider:port/account/repository or a git URL. The repository "
            "name takes lowercase letters, digits, _ and -."
        ),
    )
    p_create.add_argument(
        "--remote",
        action="store_true",
        help=(
            "Also create the repository at the provider through its API "
            "(private unless the config entry says otherwise) and push the "
            "branch main to origin."
        ),
    )
    p_create.add_argument(
        "--preview",
        action="store_true",
        help="Dry run: print the steps, write no file and run no command.",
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
    (("unsaved",), lazy("pkgmgr.cli.parser.list_cmd", "add_unsaved_subparser")),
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
        --version, else all of them.
    """
    if {"--version"} <= set(argv) <= {"--version", "--json"}:
        return []
    command = set(argv[:1])
    named = [register for names, register in _REGISTRARS if command & set(names)]
    return named or [register for _names, register in _REGISTRARS]


def create_parser(
    description_text: str, argv: Sequence[str] = ()
) -> argparse.ArgumentParser:
    """
    Args:
        description_text: the text shown above the command list of
            ``pkgmgr --help``.
        argv: the arguments to be parsed; a parser built for them knows only
            the command they start with, so its own help is incomplete.

    Returns:
        The pkgmgr parser, with every command when argv names none.
    """
    parser = DiscreetParser(
        prog="pkgmgr",
        description=description_text,
        formatter_class=ExamplesHelpFormatter,
    )
    add_version_flags(parser)

    subparsers = parser.add_subparsers(
        dest="command",
        title="commands",
        metavar="<command>",
        action=SortedSubParsersAction,
    )
    for register in _needed_registrars(argv):
        register(subparsers)
    return parser


__all__ = ["SortedSubParsersAction", "create_parser"]
