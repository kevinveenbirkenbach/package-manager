from __future__ import annotations

import argparse

from pkgmgr.cli.output.helptext import add_command, examples

from .common import SortedSubParsersAction, add_identifier_arguments


def add_make_subparsers(
    subparsers: argparse._SubParsersAction,
) -> None:
    """
    Register make command and its subcommands. They alone take options: what
    stands before them would be lost to their own defaults.
    """
    make_parser = add_command(
        subparsers,
        "make",
        "Run `make install` or `make deinstall` in each selected repository. "
        "--preview prints the command.",
        description=(
            "Run `make install` or `make deinstall` in each selected repository. "
            "Names and options stand behind the subcommand. When a run fails the "
            "others still run, and pkgmgr exits with the highest exit code."
        ),
        epilog=examples(
            "pkgmgr make install mytool --preview",
            "pkgmgr make install mytool",
            "pkgmgr make deinstall --all",
        ),
    )
    make_subparsers = make_parser.add_subparsers(
        dest="subcommand",
        title="subcommands",
        metavar="<subcommand>",
        required=True,
        action=SortedSubParsersAction,
    )
    for target in ("install", "deinstall"):
        parser = add_command(
            make_subparsers,
            target,
            f"Run `make {target}` in each selected repository. --preview prints "
            "the command.",
            epilog=examples(f"pkgmgr make {target} mytool --preview"),
        )
        add_identifier_arguments(parser)
