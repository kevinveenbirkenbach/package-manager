from __future__ import annotations

import argparse

from .common import ExamplesHelpFormatter, add_identifier_arguments, examples

BEFORE_SUBCOMMAND_HELP = (
    "Has no effect before install or deinstall: put it after the subcommand."
)


def _add_dropped_arguments(make_parser: argparse.ArgumentParser) -> None:
    """
    Args:
        make_parser: the ``make`` parser. Its own selection arguments are
            parsed and then replaced by those of the subcommand, so only
            --preview is kept, under its own name, for the handler.
    """
    make_parser.add_argument(
        "identifiers",
        nargs="*",
        help=(
            "Not usable: an identifier before the subcommand is dropped, and "
            "one after it is a usage error. Select with --all, --string, "
            "--category or --tag after the subcommand."
        ),
    )
    make_parser.add_argument(
        "--preview",
        dest="preview_before_subcommand",
        action="store_true",
        help="Dry run: print the make command instead of running it.",
    )
    for option, kwargs in (
        ("--all", {"action": "store_true"}),
        ("--category", {"nargs": "+", "default": []}),
        ("--string", {"default": ""}),
        ("--tag", {"action": "append", "default": []}),
        ("--list", {"action": "store_true"}),
    ):
        make_parser.add_argument(option, help=BEFORE_SUBCOMMAND_HELP, **kwargs)
    add_identifier_arguments(make_parser)


def add_make_subparsers(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Args:
        subparsers: the top-level subparsers that get ``make``.
    """
    make_parser = subparsers.add_parser(
        "make",
        help=(
            "Run `make install` or `make deinstall` in each selected "
            "repository; --preview prints the command."
        ),
        description=(
            "Run the make target in the directory of each selected "
            "repository. A repository whose directory is missing is "
            "skipped. When a run fails, the others still run and pkgmgr "
            "exits with the highest exit code. Put every option after "
            "install or deinstall. An identifier cannot be given: select "
            "with --all, --string, --category or --tag, or run the command "
            "inside the repository."
        ),
        epilog=examples(
            "pkgmgr make install --preview",
            "pkgmgr make install --string mytool",
            "pkgmgr make deinstall --all --preview",
            "pkgmgr make install -a PREFIX=/usr/local",
        ),
        formatter_class=ExamplesHelpFormatter,
    )
    _add_dropped_arguments(make_parser)
    make_subparsers = make_parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        metavar="{install,deinstall}",
        required=True,
    )

    for target in ("install", "deinstall"):
        summary = f"Run `make {target}` in each selected repository."
        target_parser = make_subparsers.add_parser(
            target,
            prog=f"pkgmgr make {target}",
            help=summary,
            description=(
                f"{summary} Select with --all, --string, --category or "
                "--tag, or run the command inside the repository; an "
                "identifier is a usage error here. --preview prints the "
                "command instead of running it."
            ),
        )
        target_parser.add_argument(
            "identifiers",
            nargs="*",
            help=(
                "Not usable: `make` reads the first word after it as an "
                "identifier, so a word after the subcommand is a usage "
                "error. Select with the options below."
            ),
        )
        add_identifier_arguments(target_parser)
