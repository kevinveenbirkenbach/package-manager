from __future__ import annotations

import argparse

from pkgmgr.cli.tools.workspace import AGENT_SETTINGS

from .common import add_identifier_arguments

TARGET_HELP = (
    "Absolute directory or repository identifier "
    "(default: repository of the current working directory)"
)


def add_navigation_subparsers(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Register path / explore / terminal / code / shell commands.
    """
    path_parser = subparsers.add_parser(
        "path",
        help="Print the path(s) of repository/repositories",
    )
    add_identifier_arguments(path_parser)

    explore_parser = subparsers.add_parser(
        "explore",
        help="Open repository in Nautilus file manager",
    )
    add_identifier_arguments(explore_parser)

    terminal_parser = subparsers.add_parser(
        "terminal",
        help="Open repository in a new GNOME Terminal tab",
    )
    add_identifier_arguments(terminal_parser)

    code_parser = subparsers.add_parser(
        "code",
        help="Alias of `pkgmgr workspace open`",
    )
    add_identifier_arguments(code_parser)

    shell_parser = subparsers.add_parser(
        "shell",
        help="Execute a shell command in each repository",
    )
    add_identifier_arguments(shell_parser)
    shell_parser.add_argument(
        "-c",
        "--command",
        nargs=argparse.REMAINDER,
        dest="shell_command",
        help=(
            "The command to run in each repository. One quoted word is a line for "
            'the shell, as in -c "git log | head"; several words are one program and '
            "its arguments, passed on as typed."
        ),
        default=[],
    )


def _add_agent_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--agent",
        choices=sorted(AGENT_SETTINGS),
        help=(
            "Also use the agent's settings file: claude reads and writes "
            "permissions.additionalDirectories of ~/.claude/settings.json"
        ),
    )
    parser.add_argument(
        "--settings",
        metavar="FILE",
        help="Settings file of --agent instead of its default",
    )


def _add_open_parser(workspace_subparsers: argparse._SubParsersAction) -> None:
    open_parser = workspace_subparsers.add_parser(
        "open",
        help=(
            "Create (if missing) and open <directories.workspaces>/"
            "<identifiers>.code-workspace with VS Code"
        ),
    )
    add_identifier_arguments(open_parser)


def _add_add_parser(workspace_subparsers: argparse._SubParsersAction) -> None:
    add_parser = workspace_subparsers.add_parser(
        "add",
        help=(
            "Add a directory to a workspace file, relative to it, and with "
            "--agent to the agent's settings; idempotent, atomic writes"
        ),
    )
    add_parser.add_argument("target", nargs="?", help=TARGET_HELP)
    add_parser.add_argument(
        "--workspace", required=True, metavar="FILE", help="The .code-workspace file"
    )
    _add_agent_options(add_parser)
    add_parser.add_argument(
        "--dry-run", action="store_true", help="Print the result, write nothing"
    )


def _add_check_parser(workspace_subparsers: argparse._SubParsersAction) -> None:
    check_parser = workspace_subparsers.add_parser(
        "check",
        help=(
            "Print whether a directory is in the workspace file, in the "
            "agent's settings and writable; exit 1 when not writable"
        ),
    )
    check_parser.add_argument("target", nargs="?", help=TARGET_HELP)
    check_parser.add_argument(
        "--workspace", metavar="FILE", help="The .code-workspace file"
    )
    _add_agent_options(check_parser)


def _add_locate_parser(workspace_subparsers: argparse._SubParsersAction) -> None:
    locate_parser = workspace_subparsers.add_parser(
        "locate",
        help="Print every workspace file whose folders include a directory",
    )
    locate_parser.add_argument("--folder", metavar="TARGET", help=TARGET_HELP)
    locate_parser.add_argument(
        "--root",
        metavar="DIR",
        help="Directory searched (default: directories.workspaces)",
    )


def add_workspace_subparsers(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``workspace``.
    """
    workspace_parser = subparsers.add_parser(
        "workspace",
        help="VS Code workspaces: open, add a folder, check access, locate",
    )
    workspace_subparsers = workspace_parser.add_subparsers(
        dest="subcommand",
        help="Workspace subcommands",
        required=True,
    )
    _add_open_parser(workspace_subparsers)
    _add_add_parser(workspace_subparsers)
    _add_check_parser(workspace_subparsers)
    _add_locate_parser(workspace_subparsers)
