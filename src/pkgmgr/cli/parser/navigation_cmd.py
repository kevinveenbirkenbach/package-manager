from __future__ import annotations

import argparse

from pkgmgr.cli.tools.workspace import AGENT_SETTINGS

from .common import ExamplesHelpFormatter, add_identifier_arguments, examples

TARGET_HELP = (
    "Absolute directory or repository identifier. Default: the repository "
    "that holds the current directory."
)
NO_DRY_RUN_HELP = "Has no effect: this command has no dry run."


def _add_selection_without_dry_run(parser: argparse.ArgumentParser) -> None:
    """
    Args:
        parser: a command parser that takes the repository selection and
            ignores --preview.
    """
    parser.add_argument("--preview", action="store_true", help=NO_DRY_RUN_HELP)
    add_identifier_arguments(parser)


def _add_shell_parser(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``shell``.
    """
    shell_parser = subparsers.add_parser(
        "shell",
        help=(
            "Run a shell command in each selected repository; --preview "
            "prints it instead."
        ),
        description=(
            "Run the command given after -c through the shell, once in the "
            "directory of each selected repository. The run stops at the "
            "first repository where the command fails and exits with its "
            "exit code. Put the selection before -c: everything after -c "
            "belongs to the command."
        ),
        epilog=examples(
            "pkgmgr shell --all --preview -c git status --short",
            "pkgmgr shell mytool -c make test",
            'pkgmgr shell --category web -c "git fetch && git status"',
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_identifier_arguments(shell_parser)
    shell_parser.add_argument(
        "-c",
        "--command",
        nargs=argparse.REMAINDER,
        dest="shell_command",
        help=("The shell command and its arguments. Required, and it must come last."),
        default=[],
    )


def add_navigation_subparsers(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``path``,
            ``explore``, ``terminal``, ``code`` and ``shell``.
    """
    path_parser = subparsers.add_parser(
        "path",
        help="Print the directory of each selected repository.",
        description=(
            "Print one directory per line, whether or not the working copy "
            "exists yet. Reads only. Exits 1 when no repository is "
            "selected."
        ),
        epilog=examples(
            'cd "$(pkgmgr path mytool)"',
            "pkgmgr path --all",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_identifier_arguments(path_parser)

    explore_parser = subparsers.add_parser(
        "explore",
        help="Open each selected repository in the Nautilus file manager.",
        description=(
            "Start nautilus on the directory of each selected repository. "
            "Needs a desktop session with Nautilus installed."
        ),
    )
    _add_selection_without_dry_run(explore_parser)

    terminal_parser = subparsers.add_parser(
        "terminal",
        help="Open each selected repository in a new GNOME Terminal tab.",
        description=(
            "Start gnome-terminal with a new tab in the directory of each "
            "selected repository. Needs a desktop session with GNOME "
            "Terminal installed."
        ),
    )
    _add_selection_without_dry_run(terminal_parser)

    code_parser = subparsers.add_parser(
        "code",
        help=(
            "Open the selected repositories in one VS Code workspace; same "
            "as `pkgmgr workspace open`."
        ),
        description=WORKSPACE_OPEN_DESCRIPTION,
        epilog=examples("pkgmgr code mytool othertool"),
        formatter_class=ExamplesHelpFormatter,
    )
    _add_selection_without_dry_run(code_parser)

    _add_shell_parser(subparsers)


WORKSPACE_OPEN_DESCRIPTION = (
    "Open <directories.workspaces>/<identifiers>.code-workspace (default "
    "directory ~/Workspaces, identifiers sorted and joined with _) with the "
    "VS Code command `code`. A missing file is created with the selected "
    "repositories as folders. An existing file is opened as it is, with a "
    "warning when it lacks one of the repositories. Every repository needs "
    "an identifier without a slash, so a name that is unique in the config "
    "or an alias."
)


def _add_agent_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--agent",
        choices=sorted(AGENT_SETTINGS),
        help=(
            "Also use the settings file of this agent. claude: "
            "permissions.additionalDirectories of ~/.claude/settings.json."
        ),
    )
    parser.add_argument(
        "--settings",
        metavar="FILE",
        help="Settings file of --agent instead of its default. Needs --agent.",
    )


def _add_open_parser(workspace_subparsers: argparse._SubParsersAction) -> None:
    open_parser = workspace_subparsers.add_parser(
        "open",
        help=(
            "Open the selected repositories in one VS Code workspace and "
            "create its workspace file when missing."
        ),
        description=WORKSPACE_OPEN_DESCRIPTION,
        epilog=examples("pkgmgr workspace open mytool othertool"),
        formatter_class=ExamplesHelpFormatter,
    )
    _add_selection_without_dry_run(open_parser)


def _add_add_parser(workspace_subparsers: argparse._SubParsersAction) -> None:
    add_parser = workspace_subparsers.add_parser(
        "add",
        help=(
            "Add a directory to a workspace file and, with --agent, to the "
            "agent's settings; --dry-run prints the result."
        ),
        description=(
            "Add the directory to the folders of the workspace file, as a "
            "path relative to that file. With --agent claude also add it to "
            "permissions.additionalDirectories of the settings file. A "
            "directory that is listed already is reported as present, so "
            "the command can run twice. Prints one line per file: "
            "`workspace:` or `settings:`, then `added` or `present` and the "
            "file. A file with comments is refused, because the rewrite "
            "would drop them. Exit 2 on a usage error."
        ),
        epilog=examples(
            "pkgmgr workspace add --workspace ~/Workspaces/all.code-workspace --dry-run",
            "pkgmgr workspace add /srv/data --workspace ~/Workspaces/all.code-workspace "
            "--agent claude",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    add_parser.add_argument("target", nargs="?", help=TARGET_HELP)
    add_parser.add_argument(
        "--workspace",
        required=True,
        metavar="FILE",
        help="The .code-workspace file to change. Required.",
    )
    _add_agent_options(add_parser)
    add_parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Dry run: print the result and write nothing.",
    )


def _add_check_parser(workspace_subparsers: argparse._SubParsersAction) -> None:
    check_parser = workspace_subparsers.add_parser(
        "check",
        help=(
            "Print whether a directory is in the workspace file, in the "
            "agent's settings and writable; exit 1 when not writable."
        ),
        description=(
            "Print `workspace:` and, with --agent, `settings:` as yes, no "
            "or - (skipped or file missing), then `writable:` yes or no. "
            "With --agent a directory that is not writable also gets a "
            "`restart:` line: `needed` when the settings file lists it, "
            "else `not enough, add it first`. Reads only. Exit 0 when "
            "writable, 1 when not, 2 on a usage error."
        ),
        epilog=examples(
            "pkgmgr workspace check --workspace ~/Workspaces/all.code-workspace "
            "--agent claude",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    check_parser.add_argument("target", nargs="?", help=TARGET_HELP)
    check_parser.add_argument(
        "--workspace",
        metavar="FILE",
        help="The .code-workspace file to look in. Left out, it is skipped.",
    )
    _add_agent_options(check_parser)


def _add_locate_parser(workspace_subparsers: argparse._SubParsersAction) -> None:
    locate_parser = workspace_subparsers.add_parser(
        "locate",
        help="Print every workspace file whose folders include a directory.",
        description=(
            "Search --root for .code-workspace files, the editor's History "
            "copies left out, and print each one that lists the directory. "
            "Reads only."
        ),
        epilog=examples(
            "pkgmgr workspace locate",
            "pkgmgr workspace locate --folder mytool --root ~/Workspaces",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    locate_parser.add_argument("--folder", metavar="TARGET", help=TARGET_HELP)
    locate_parser.add_argument(
        "--root",
        metavar="DIR",
        help="Directory to search. Default: directories.workspaces.",
    )


def add_workspace_subparsers(subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``workspace``.
    """
    workspace_parser = subparsers.add_parser(
        "workspace",
        help=(
            "Open VS Code workspace files, add a folder to one, check "
            "access and find the files that list a folder."
        ),
        description=(
            "Work with VS Code .code-workspace files and, with --agent, "
            "with the directories an agent may write to."
        ),
    )
    workspace_subparsers = workspace_parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
    )
    _add_open_parser(workspace_subparsers)
    _add_add_parser(workspace_subparsers)
    _add_check_parser(workspace_subparsers)
    _add_locate_parser(workspace_subparsers)
