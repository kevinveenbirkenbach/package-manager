from __future__ import annotations

import sys
from collections.abc import Callable
from contextlib import nullcontext
from typing import Any

from pkgmgr.actions.mirror import (
    diff_mirrors,
    list_mirrors,
    merge_mirrors,
    set_mirror_visibility,
    setup_mirrors,
)
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail, fail_without_selection
from pkgmgr.cli.selection import lacks_named_checkout
from pkgmgr.core.config.save import user_config_lock

Repository = dict[str, Any]
Selection = dict[str, Any]


def _named_are_cloned(ctx: CLIContext, args: Any, selection: Selection) -> bool:
    return not lacks_named_checkout(args, ctx, selection["selected_repos"], ".git")


def _list(_ctx: CLIContext, args: Any, selection: Selection) -> bool:
    return list_mirrors(**selection, source=args.source)


def _diff(_ctx: CLIContext, _args: Any, selection: Selection) -> bool:
    return diff_mirrors(**selection)


def _merge(ctx: CLIContext, args: Any, selection: Selection) -> bool:
    """
    Args:
        ctx: the CLI context.
        args: the parsed 'mirror merge' arguments.
        selection: the repositories whose mirrors are merged; a merge into the
            config holds the user config lock from load to save.
    """
    if args.source == args.target:
        fail(
            f"mirror merge: source and target are both {args.source}; give one as "
            "config and the other as file, e.g. `pkgmgr mirror merge config "
            "file`.",
            2,
        )

    path = args.config_path or ctx.user_config_path
    writes = args.target == "config" and bool(path) and not args.preview
    with user_config_lock(path) if writes else nullcontext():
        done = merge_mirrors(
            **selection,
            source=args.source,
            target=args.target,
            preview=args.preview,
            user_config_path=path,
        )
    return done and (args.target == "config" or _named_are_cloned(ctx, args, selection))


def _setup(ctx: CLIContext, args: Any, selection: Selection) -> bool:
    done = setup_mirrors(**selection, preview=args.preview, remote=False)
    return done and _named_are_cloned(ctx, args, selection)


def _check(_ctx: CLIContext, args: Any, selection: Selection) -> bool:
    return setup_mirrors(**selection, preview=args.preview, local=False)


def _provision(_ctx: CLIContext, args: Any, selection: Selection) -> bool:
    return setup_mirrors(
        **selection,
        preview=args.preview,
        local=False,
        ensure_remote=True,
        ensure_visibility="public" if args.public else None,
    )


def _visibility(_ctx: CLIContext, args: Any, selection: Selection) -> bool:
    return set_mirror_visibility(
        **selection, visibility=args.visibility, preview=args.preview
    )


SUBCOMMANDS: dict[str, Callable[[CLIContext, Any, Selection], bool]] = {
    "check": _check,
    "diff": _diff,
    "list": _list,
    "merge": _merge,
    "provision": _provision,
    "setup": _setup,
    "visibility": _visibility,
}


def handle_mirror_command(
    ctx: CLIContext,
    args: Any,
    selected: list[Repository],
) -> None:
    """
    Args:
        ctx: the CLI context.
        args: the parsed ``pkgmgr mirror`` arguments.
        selected: the repositories whose mirrors are shown or changed.

    Raises:
        SystemExit: code 1 when no repository is selected, or after every one was
            attempted, when something was not done for one of them; code 2 on a
            usage error.
    """
    if not selected:
        fail_without_selection(f"mirror {args.subcommand}", args)
    selection = {
        "selected_repos": selected,
        "repositories_base_dir": ctx.repositories_base_dir,
        "all_repos": ctx.all_repositories,
    }
    if not SUBCOMMANDS[args.subcommand](ctx, args, selection):
        sys.exit(1)
