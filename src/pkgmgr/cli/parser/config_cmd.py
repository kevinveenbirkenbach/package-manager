from __future__ import annotations

import argparse

from pkgmgr.actions.config.add import OPTIONAL_FIELDS, REQUIRED_FIELDS

from .common import add_identifier_arguments


def _add_config_add(config_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        config_subparsers: The subparsers of the config command.
    """
    config_add = config_subparsers.add_parser(
        "add",
        help=(
            "Add a repository entry from --provider, --account and "
            "--repository, or interactively when run in a terminal without flags"
        ),
    )
    for field in REQUIRED_FIELDS + OPTIONAL_FIELDS:
        config_add.add_argument(
            f"--{field}",
            dest=f"entry_{field}",
            metavar=field.upper(),
            help=f"The entry's {field}",
        )
    config_add.add_argument(
        "--no-command",
        dest="entry_no_command",
        action="store_true",
        help="Declare that the repository has no command (writes command: null)",
    )
    config_add.add_argument(
        "--ignore",
        dest="entry_ignore",
        action="store_true",
        help="Mark the entry as ignored",
    )


def add_config_subparsers(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Register config command and its subcommands.
    """
    config_parser = subparsers.add_parser(
        "config",
        help="Manage configuration",
    )
    config_subparsers = config_parser.add_subparsers(
        dest="subcommand",
        help="Config subcommands",
        required=True,
    )

    config_show = config_subparsers.add_parser(
        "show",
        help="Show configuration",
    )
    add_identifier_arguments(config_show)

    _add_config_add(config_subparsers)

    config_subparsers.add_parser(
        "edit",
        help="Edit configuration file with nano",
    )

    config_subparsers.add_parser(
        "init",
        help="Initialize user configuration by scanning the base directory",
    )

    config_delete = config_subparsers.add_parser(
        "delete",
        help="Delete repository entry from user config",
    )
    add_identifier_arguments(config_delete)

    config_ignore = config_subparsers.add_parser(
        "ignore",
        help="Set ignore flag for repository entries in user config",
    )
    add_identifier_arguments(config_ignore)
    config_ignore.add_argument(
        "--set",
        choices=["true", "false"],
        required=True,
        help="Set ignore to true or false",
    )

    config_subparsers.add_parser(
        "update",
        help=(
            "Update default config files in ~/.config/pkgmgr/ from the "
            "installed pkgmgr package (does not touch config.yaml)."
        ),
    )
