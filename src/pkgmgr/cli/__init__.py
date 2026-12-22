from __future__ import annotations

import os

from pkgmgr.core.config.load import load_config

from .commands.version import print_own_version
from .context import CLIContext
from .dispatch import dispatch_command
from .parser import create_parser

__all__ = ["CLIContext", "create_parser", "dispatch_command", "main"]


USER_CONFIG_PATH = os.path.expanduser("~/.config/pkgmgr/config.yaml")

DESCRIPTION_TEXT = """\
pkgmgr manages many git repositories from one command line. It clones,
updates, installs, releases and mirrors the repositories listed in its
config.

start here:
  pkgmgr list --all        show every repository and its state
  pkgmgr install NAME      clone a repository and install its command
  pkgmgr update --all      pull every repository and install it again
  pkgmgr push              sign and push the current branch to all mirrors
  pkgmgr release patch     bump the version, tag, push and publish

A repository is named by its identifier: provider/account/repository, its
name when that is unique in the config, or its alias. Without an identifier
a command acts on the repository that holds the current directory; --all
selects every repository.

Before a command changes something, look at its dry run. Most commands take
--preview, some take --dry-run, and the cleanup commands only print a plan
until --apply. The help of each command names its option.

Run "pkgmgr <command> --help" for the options and examples of a command.
The user config is ~/.config/pkgmgr/config.yaml. The documentation is at
https://github.com/kevinveenbirkenbach/package-manager/tree/main/docs
"""


def main() -> None:
    """
    Raises:
        SystemExit: with the exit code of the command, or 2 on a usage
            error.
    """

    parser = create_parser(DESCRIPTION_TEXT)
    args = parser.parse_args()

    if args.version:
        print_own_version(as_json=args.version_json)
        return
    if args.version_json:
        parser.error("--json before the command needs --version")

    config_merged = load_config(USER_CONFIG_PATH)

    directories = config_merged.get("directories") or {}
    repositories_dir = os.path.expanduser(
        directories.get("repositories", "~/Repositories")
    )
    binaries_dir = os.path.expanduser(directories.get("binaries", "~/.local/bin"))

    config_merged.setdefault("directories", {})
    config_merged["directories"]["repositories"] = repositories_dir
    config_merged["directories"]["binaries"] = binaries_dir

    all_repositories = config_merged.get("repositories", [])

    ctx = CLIContext(
        config_merged=config_merged,
        repositories_base_dir=repositories_dir,
        all_repositories=all_repositories,
        binaries_dir=binaries_dir,
        user_config_path=USER_CONFIG_PATH,
    )

    if not getattr(args, "command", None):
        parser.print_help()
        return

    dispatch_command(args, ctx)


if __name__ == "__main__":
    main()
