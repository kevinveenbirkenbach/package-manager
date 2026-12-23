from __future__ import annotations

import sys
from typing import Any

from pkgmgr.actions.proxy import exec_proxy_command
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail_without_selection
from pkgmgr.cli.selection import lacks_named_checkout

Repository = dict[str, Any]


def handle_make(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Args:
        args: the parsed ``pkgmgr make`` arguments.
        ctx: the CLI context.
        selected: the repositories whose make target runs.

    Raises:
        SystemExit: with code 1 when no repository is selected, with the
            highest exit code of the make runs when one failed, else 0.
    """
    if not selected:
        fail_without_selection(f"make {args.subcommand}", args)
    exec_proxy_command(
        "make",
        selected,
        ctx.repositories_base_dir,
        ctx.all_repositories,
        args.subcommand,
        getattr(args, "extra_args", []),
        getattr(args, "preview", False),
    )
    sys.exit(int(lacks_named_checkout(args, ctx, selected)))
