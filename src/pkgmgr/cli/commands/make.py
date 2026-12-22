from __future__ import annotations

import sys
from typing import Any

from pkgmgr.actions.proxy import exec_proxy_command
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.errors import fail_without_selection

Repository = dict[str, Any]


def handle_make(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Args:
        args: the parsed ``pkgmgr make`` arguments; --preview counts
            before and after the subcommand.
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
        getattr(args, "preview", False)
        or getattr(args, "preview_before_subcommand", False),
    )
    sys.exit(0)
