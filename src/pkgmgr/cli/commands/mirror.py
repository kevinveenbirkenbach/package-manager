from __future__ import annotations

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
from pkgmgr.cli.errors import fail, fail_without_selection
from pkgmgr.core.config.save import user_config_lock

Repository = dict[str, Any]


def _merge(ctx: CLIContext, args: Any, selected: list[Repository]) -> None:
    """
    Args:
        ctx: the CLI context.
        args: the parsed 'mirror merge' arguments.
        selected: the repositories whose mirrors are merged; a merge into the
            config holds the user config lock from load to save.
    """
    source = getattr(args, "source", None)
    target = getattr(args, "target", None)
    preview = getattr(args, "preview", False)

    if source == target:
        fail(
            f"mirror merge: source and target are both {source}; give one as "
            "config and the other as file, e.g. `pkgmgr mirror merge config "
            "file`.",
            2,
        )

    explicit_config_path = getattr(args, "config_path", None)
    user_config_path = explicit_config_path or getattr(ctx, "user_config_path", None)

    writes = target == "config" and bool(user_config_path) and not preview
    with user_config_lock(user_config_path) if writes else nullcontext():
        merge_mirrors(
            selected_repos=selected,
            repositories_base_dir=ctx.repositories_base_dir,
            all_repos=ctx.all_repositories,
            source=source,
            target=target,
            preview=preview,
            user_config_path=user_config_path,
        )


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
        SystemExit: with code 1 when no repository is selected, 2 on a
            usage error.
    """
    subcommand = getattr(args, "subcommand", None)
    if not selected:
        fail_without_selection(f"mirror {subcommand}", args)

    if subcommand == "list":
        source = getattr(args, "source", "all")
        list_mirrors(
            selected_repos=selected,
            repositories_base_dir=ctx.repositories_base_dir,
            all_repos=ctx.all_repositories,
            source=source,
        )
        return

    if subcommand == "diff":
        diff_mirrors(
            selected_repos=selected,
            repositories_base_dir=ctx.repositories_base_dir,
            all_repos=ctx.all_repositories,
        )
        return

    if subcommand == "merge":
        _merge(ctx, args, selected)
        return

    if subcommand == "setup":
        preview = getattr(args, "preview", False)
        setup_mirrors(
            selected_repos=selected,
            repositories_base_dir=ctx.repositories_base_dir,
            all_repos=ctx.all_repositories,
            preview=preview,
            local=True,
            remote=False,
            ensure_remote=False,
            ensure_visibility=None,
        )
        return

    if subcommand == "check":
        preview = getattr(args, "preview", False)
        setup_mirrors(
            selected_repos=selected,
            repositories_base_dir=ctx.repositories_base_dir,
            all_repos=ctx.all_repositories,
            preview=preview,
            local=False,
            remote=True,
            ensure_remote=False,
            ensure_visibility=None,
        )
        return

    if subcommand == "provision":
        preview = getattr(args, "preview", False)
        public = bool(getattr(args, "public", False))

        setup_mirrors(
            selected_repos=selected,
            repositories_base_dir=ctx.repositories_base_dir,
            all_repos=ctx.all_repositories,
            preview=preview,
            local=False,
            remote=True,
            ensure_remote=True,
            ensure_visibility="public" if public else None,
        )
        return

    if subcommand == "visibility":
        preview = getattr(args, "preview", False)
        visibility = getattr(args, "visibility", None)
        if visibility not in ("private", "public"):
            fail("mirror visibility: give private or public.", 2)

        set_mirror_visibility(
            selected_repos=selected,
            repositories_base_dir=ctx.repositories_base_dir,
            all_repos=ctx.all_repositories,
            visibility=visibility,
            preview=preview,
        )
        return

    fail(f"mirror: unknown subcommand {subcommand}", 2)
