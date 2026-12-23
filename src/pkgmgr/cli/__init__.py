from __future__ import annotations

import os
from typing import Any

import yaml

from pkgmgr.core.config.load import load_config

from .commands.version import print_own_version
from .context import CLIContext
from .dispatch import dispatch_command
from .errors import BUGS, USER_ERRORS, fail, fail_for
from .parser import create_parser

__all__ = ["CLIContext", "create_parser", "dispatch_command", "main"]


USER_CONFIG_PATH = os.path.expanduser("~/.config/pkgmgr/config.yaml")

DESCRIPTION_TEXT = """\
pkgmgr manages many git repositories from one command line. It clones,
updates, installs, releases and mirrors the repositories listed in its
config.

start here:
  pkgmgr config add        add a repository to the user config
  pkgmgr list --all        show the repositories and their state
  pkgmgr install NAME      clone a repository and install its command
  pkgmgr update NAME       pull a repository and install it again
  pkgmgr push              sign and push the current branch to all mirrors
  pkgmgr release patch     bump the version, tag, push and publish

A repository is named by its identifier: provider/account/repository, its
name when that is unique in the config, or its alias. Without an identifier
a command acts on the repository that holds the current directory; --all
selects every repository that is not marked ignore. The config holds a
default list of repositories from the start, and --all selects them too.

Before a command changes something, look at its dry run. Most commands take
--preview, some take --dry-run, and the cleanup commands only print a plan
until --apply. The help of each command names its option. `pkgmgr delete`
removes the whole directory of a repository, not only a link.

Run "pkgmgr <command> --help" for the options and examples of a command.
The user config is ~/.config/pkgmgr/config.yaml. The documentation is at
https://github.com/kevinveenbirkenbach/package-manager/tree/main/docs
"""


def _load_config() -> dict[str, Any]:
    """
    Returns:
        The merged configuration.

    Raises:
        SystemExit: with code 1 when a config file cannot be read, is not
            valid YAML or UTF-8, or has the wrong shape, such as a
            `repositories` key without a list.
    """
    try:
        config = load_config(USER_CONFIG_PATH)
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as error:
        fail(
            f"config: cannot load the configuration: {error}\n"
            f"Nothing was run. Fix the file in an editor; the user config is "
            f"{USER_CONFIG_PATH}.",
            1,
        )
    except (TypeError, AttributeError) as error:
        fail(
            f"config: the configuration has the wrong shape: {error}\n"
            "Nothing was run. `directories` must be a mapping and "
            "`repositories` a list of entries; a key without a value is not "
            f"allowed. Fix the file in an editor; the user config is "
            f"{USER_CONFIG_PATH}.",
            1,
        )
    return config


def main() -> None:
    """
    Raises:
        SystemExit: with the exit code of the command, 2 on a usage
            error, 1 on a failure the user can cause, 130 on an interrupt.
    """

    parser = create_parser(DESCRIPTION_TEXT)
    args = parser.parse_args()

    if args.version:
        print_own_version(as_json=args.version_json)
        return
    if args.version_json:
        parser.error("--json before the command needs --version")

    config_merged = _load_config()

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

    try:
        dispatch_command(args, ctx)
    except BUGS:
        raise
    except USER_ERRORS as error:
        fail_for(args.command, error)


if __name__ == "__main__":
    main()
