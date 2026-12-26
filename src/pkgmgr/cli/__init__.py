from __future__ import annotations

import io
import os
import sys
from typing import Any

import yaml

from pkgmgr.core.config.load import load_config
from pkgmgr.core.lazy import lazy

from .context import CLIContext
from .dispatch import dispatch_command
from .output.errors import BUGS, USER_ERRORS, fail, fail_for
from .parser import create_parser

__all__ = ["CLIContext", "create_parser", "dispatch_command", "main"]
print_own_version = lazy("pkgmgr.cli.commands.version", "print_own_version")


USER_CONFIG_PATH = os.path.expanduser("~/.config/pkgmgr/config.yaml")

DESCRIPTION_TEXT = """\
pkgmgr manages many git repositories from one command line. It clones,
updates, installs, releases and mirrors the repositories listed in its
config.

start here:
  pkgmgr clone ADDRESS     clone a repository and add it to the user config
  pkgmgr config add DIR    add a clone that you have already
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


def _print_every_name() -> None:
    """
    Show bytes of a file name that are no UTF-8 as escapes, instead of ending
    the command half way when it prints the name.
    """
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(errors="backslashreplace")


def _load_config() -> dict[str, Any]:
    """
    Returns:
        The merged configuration.

    Raises:
        SystemExit: with code 1 when a config file cannot be read, is not
            valid YAML or UTF-8, or has the wrong shape, such as
            `repositories` that is no list.
    """
    try:
        return load_config(USER_CONFIG_PATH)
    except (yaml.YAMLError, OSError, UnicodeDecodeError) as error:
        problem = f"cannot be loaded: {error}"
    except (TypeError, AttributeError) as error:
        problem = (
            f"has the wrong shape: {error}\n`directories` must be a mapping and "
            "`repositories` a list of entries"
        )
    print(
        f"[ERROR] config: the configuration {problem}\nNothing was run. Fix the "
        "file, for example with `pkgmgr config edit`; the user config is "
        f"{USER_CONFIG_PATH}.",
        file=sys.stderr,
    )
    raise SystemExit(1)


def _directory(directories: dict[str, Any], name: str, usual: str) -> str:
    """
    Args:
        directories: that section of the config.
        name: the directory to look up.
        usual: where it is when the config leaves it empty.

    Returns:
        Its path, with the home directory in place of ~.

    Raises:
        SystemExit: with code 1 when the config holds something else there.
    """
    path = directories.get(name) or usual
    if not isinstance(path, str):
        fail(
            f"config: `directories.{name}` must be a path, not {path!r}. Nothing was "
            "run. Fix it with `pkgmgr config edit`; the user config is "
            f"{USER_CONFIG_PATH}.",
            1,
        )
    return os.path.expanduser(path)


def _context(args) -> CLIContext:
    """
    Args:
        args: the parsed arguments; 'config edit' gets an empty config, because it
            has to start when the config cannot be read.

    Returns:
        The merged config with both directories resolved, and what follows from it.
    """
    editing = args.command == "config" and args.subcommand == "edit"
    config_merged = {} if editing else _load_config()

    directories = config_merged.get("directories") or {}
    repositories_dir = _directory(directories, "repositories", "~/Repositories")
    binaries_dir = _directory(directories, "binaries", "~/.local/bin")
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
    Raises:
        SystemExit: with the exit code of the command, 2 on a usage
            error, 1 on a failure the user can cause, 130 on an interrupt.
    """

    _print_every_name()
    argv = sys.argv[1:]
    parser = create_parser(DESCRIPTION_TEXT, argv)
    args = parser.parse_args(argv)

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
    except BUGS:
        raise
    except USER_ERRORS as error:
        fail_for(args.command, error)


if __name__ == "__main__":
    main()
