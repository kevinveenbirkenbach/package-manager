from __future__ import annotations

import argparse

from pkgmgr.actions.config.add import OPTIONAL_FIELDS, REQUIRED_FIELDS
from pkgmgr.cli.output.helptext import ExamplesHelpFormatter, examples

from .common import add_identifier_arguments

USER_CONFIG = "~/.config/pkgmgr/config.yaml"
USER_CONFIG_IDENTIFIERS_HELP = (
    "Repository identifier of an entry in the user config: "
    "provider/account/repository, the repository name when it is unique "
    "there, or the alias. Required: --all is refused, and the filters have "
    "no effect."
)
FIELD_HELP = {
    "provider": "Host of the repository, e.g. github.com. Required.",
    "account": "User or organization that owns the repository. Required.",
    "repository": "Name of the repository. Required.",
    "command": (
        "Command the alias runs. Left out, pkgmgr looks for the command in "
        "the repository."
    ),
    "description": "Description shown by `pkgmgr list --description`.",
    "replacement": (
        "Host and path, e.g. gitlab.com/alice/mytool, that an https clone "
        "uses instead of provider/account/repository."
    ),
    "alias": "Short name: an identifier and the name of the installed command.",
}


def _add_config_add(config_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        config_subparsers: The subparsers of the config command.
    """
    config_add = config_subparsers.add_parser(
        "add",
        help=(
            "Add repositories to the user config by address or folder; "
            "--preview shows them first. Flags or questions add one."
        ),
        description=(
            f"Append repository entries to {USER_CONFIG}.\n\n"
            "Give addresses, folders or both. A folder stays where it is, and "
            "its entry comes from the address of its remote origin. An entry "
            "that the config has already is not changed. Exit 0 when all are in "
            "the config at the end, 1 when a folder was left out, 2 when an "
            "address is refused, and then nothing is added.\n\n"
            "With flags one entry is written at once: exit 2 when a required "
            "flag is missing, exit 1 when the entry exists already. Without "
            "anything on a terminal pkgmgr asks for each field and for a "
            "confirmation."
        ),
        epilog=examples(
            "pkgmgr config add https://github.com/alice/mytool",
            "pkgmgr config add ~/old/* --preview",
            "pkgmgr config add --provider github.com --account alice "
            "--repository mytool --alias mt",
            "pkgmgr config add",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    config_add.add_argument(
        "items",
        nargs="*",
        metavar="address_or_folder",
        help=(
            "An https or SSH address, a folder that holds a clone, or "
            "provider/account/repository. What exists here is a folder. An "
            "address must hold no password and no token."
        ),
    )
    config_add.add_argument(
        "--preview",
        action="store_true",
        help="Dry run: print the entries for addresses and folders, write nothing.",
    )
    _add_entry_flags(config_add)


def _add_entry_flags(config_add: argparse.ArgumentParser) -> None:
    """
    Args:
        config_add: the parser of `config add`, which gets one flag per field of
            an entry.
    """
    for field in REQUIRED_FIELDS + OPTIONAL_FIELDS:
        config_add.add_argument(
            f"--{field}",
            dest=f"entry_{field}",
            metavar=field.upper(),
            help=FIELD_HELP[field],
        )
    config_add.add_argument(
        "--no-command",
        dest="entry_no_command",
        action="store_true",
        help=(
            "Declare that the repository has no command (writes command: "
            "null). Excludes --command."
        ),
    )
    config_add.add_argument(
        "--ignore",
        dest="entry_ignore",
        action="store_true",
        help="Mark the entry as ignored, so --all and the filters skip it.",
    )


def _add_config_show(config_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        config_subparsers: The subparsers of the config command.
    """
    config_show = config_subparsers.add_parser(
        "show",
        help="Print the merged config, or its entries of the given repositories.",
        description=(
            "Without identifiers, or with --all, print the whole config as "
            "YAML: the defaults that ship with pkgmgr merged with "
            f"{USER_CONFIG}. With identifiers, print those entries of the "
            "merged config. Exit code 2 when an identifier matches no "
            "repository or several. A password inside an address is shown as "
            "***. Reads only. The filters --category, --string and --tag, and "
            "--list, have no effect here."
        ),
        epilog=examples(
            "pkgmgr config show",
            "pkgmgr config show mytool",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    config_show.add_argument(
        "identifiers",
        nargs="*",
        help=(
            "Repository identifier: provider/account/repository, the repository "
            "name when it is unique in the config, or the alias. Default: print "
            "the whole config."
        ),
    )
    add_identifier_arguments(config_show)


def _add_config_writers(config_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        config_subparsers: The subparsers of the config command.
    """
    config_delete = config_subparsers.add_parser(
        "delete",
        help=(
            "Delete repository entries from the user config; --preview "
            "prints them and deletes nothing."
        ),
        description=(
            f"Remove the named entries from {USER_CONFIG}. The working copy "
            "on disk and the installed command stay. Exit code 2, and nothing is "
            "deleted, when a name matches no entry there or several."
        ),
        epilog=examples(
            "pkgmgr config delete mytool --preview",
            "pkgmgr config delete github.com/alice/mytool",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    config_delete.add_argument(
        "identifiers", nargs="*", help=USER_CONFIG_IDENTIFIERS_HELP
    )
    add_identifier_arguments(config_delete)

    config_ignore = config_subparsers.add_parser(
        "ignore",
        help=(
            "Set or clear the ignore flag of entries in the user config; "
            "--preview prints the change and writes nothing."
        ),
        description=(
            "An ignored repository is skipped by --all and by the filters, "
            "and still selected when its identifier is given. Exit code 2, and "
            "nothing is written, when a name matches no entry there or several."
        ),
        epilog=examples(
            "pkgmgr config ignore mytool --set true",
            "pkgmgr config ignore mytool --set false --preview",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    config_ignore.add_argument(
        "identifiers", nargs="*", help=USER_CONFIG_IDENTIFIERS_HELP
    )
    add_identifier_arguments(config_ignore)
    config_ignore.add_argument(
        "--set",
        choices=["true", "false"],
        required=True,
        help="The new value of the ignore flag.",
    )


def _add_config_edit_init(config_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        config_subparsers: The subparsers of the config command.
    """
    config_subparsers.add_parser(
        "edit",
        help=f"Open {USER_CONFIG} in nano.",
        description=(
            f"Open {USER_CONFIG} in the editor nano and create its "
            "directory when it is missing. Exits with nano's exit code."
        ),
    )

    config_subparsers.add_parser(
        "init",
        help=(
            "Add every directory found at the place of a repository to the "
            "user config, marked as ignored."
        ),
        description=(
            "Scan <directories.repositories>/<provider>/<account>/"
            "<repository> and append an entry for every directory the "
            "config does not know yet. A new entry gets ignore: true, and "
            "neither a pinned commit nor an alias. Clear the flag with `pkgmgr "
            "config ignore <identifier> --set false`. There is no dry run."
        ),
    )


def _add_config_update(config_subparsers: argparse._SubParsersAction) -> None:
    """
    Args:
        config_subparsers: The subparsers of the config command.
    """
    config_subparsers.add_parser(
        "update",
        help=(
            "Overwrite the default config files in ~/.config/pkgmgr/ with "
            "those of the installed pkgmgr; config.yaml stays."
        ),
        description=(
            "Copy every *.yml and *.yaml file of the installed pkgmgr "
            "package into ~/.config/pkgmgr/ and overwrite files of the "
            "same name. The user config config.yaml is never touched. "
            "There is no dry run."
        ),
    )


def add_config_subparsers(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``config``.
    """
    config_parser = subparsers.add_parser(
        "config",
        help="Show and change the config that lists the repositories.",
        description=(
            "pkgmgr reads the defaults that ship with it and merges "
            f"{USER_CONFIG} over them. These commands show the result and "
            "change the user config."
        ),
    )
    config_subparsers = config_parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
    )

    _add_config_show(config_subparsers)
    _add_config_add(config_subparsers)

    _add_config_edit_init(config_subparsers)
    _add_config_writers(config_subparsers)
    _add_config_update(config_subparsers)
