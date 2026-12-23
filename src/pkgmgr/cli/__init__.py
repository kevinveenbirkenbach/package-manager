from __future__ import annotations

import io
import os
import sys

from pkgmgr.core.config.load import load_config

from .commands.version import print_own_version
from .context import CLIContext
from .dispatch import dispatch_command
from .parser import create_parser

__all__ = ["CLIContext", "create_parser", "dispatch_command", "main"]


# User config lives in the home directory:
#   ~/.config/pkgmgr/config.yaml
USER_CONFIG_PATH = os.path.expanduser("~/.config/pkgmgr/config.yaml")

DESCRIPTION_TEXT = """\
\033[1;32mPackage Manager 🤖📦\033[0m
\033[3mKevin's multi-distro package and workflow manager.\033[0m
\033[1;34mKevin Veen-Birkenbach\033[0m – \033[4mhttps://s.veen.world/pkgmgr\033[0m

Built in \033[1;33mPython\033[0m on top of \033[1;33mNix flakes\033[0m to manage many
repositories and packaging formats (pyproject.toml, flake.nix,
PKGBUILD, debian, Ansible, …) with one CLI.

For details on any command, run:
  \033[1mpkgmgr <command> --help\033[0m
"""


def _print_every_name() -> None:
    """
    Show bytes of a file name that are no UTF-8 as escapes, instead of ending
    the command half way when it prints the name.
    """
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")


def _context(args) -> CLIContext:
    """
    Args:
        args: the parsed arguments; 'config edit' gets an empty config, because it
            has to start when the config cannot be read.

    Returns:
        The merged config with both directories resolved, and what follows from it.
    """
    editing = args.command == "config" and args.subcommand == "edit"
    config_merged = {} if editing else load_config(USER_CONFIG_PATH)

    directories = config_merged.get("directories") or {}
    repositories_dir = os.path.expanduser(
        directories.get("repositories", "~/Repositories")
    )
    binaries_dir = os.path.expanduser(directories.get("binaries", "~/.local/bin"))
    config_merged["directories"] = {
        **directories,
        "repositories": repositories_dir,
        "binaries": binaries_dir,
    }

    return CLIContext(
        config_merged=config_merged,
        repositories_base_dir=repositories_dir,
        all_repositories=config_merged.get("repositories", []),
        binaries_dir=binaries_dir,
        user_config_path=USER_CONFIG_PATH,
    )


def main() -> None:
    """
    Entry point for the pkgmgr CLI.

    Raises:
        SystemExit: code 1 after a line about a failure that can be expected, 130
            after Ctrl-C.
    """

    _print_every_name()
    parser = create_parser(DESCRIPTION_TEXT)
    args = parser.parse_args()

    if args.version:
        print_own_version(as_json=args.version_json)
        return
    if args.version_json:
        parser.error("--json before the command needs --version")

    ctx = _context(args)
    if not args.command:
        parser.print_help()
        return

    try:
        dispatch_command(args, ctx)
    except (EOFError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\n[ERROR] Interrupted.", file=sys.stderr)
        sys.exit(130)


if __name__ == "__main__":
    main()
