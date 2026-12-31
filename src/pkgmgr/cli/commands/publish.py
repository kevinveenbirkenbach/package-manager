from __future__ import annotations

import os
import shlex
import sys
from typing import Any

from pkgmgr.actions.publish import (
    ProjectNotChosenError,
    ensure_chosen_project,
    publish,
)
from pkgmgr.actions.release.git_ops import here
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail_without_selection
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import full_identifier, get_repo_identifier
from pkgmgr.core.repository.selected import has_explicit_selection

Repository = dict[str, Any]


def in_bulk(args) -> bool:
    """
    Args:
        args: the parsed arguments.

    Returns:
        Whether --all or a filter picked the repositories, so that the user has
        neither named them nor stands in one.
    """
    return has_explicit_selection(args) and not getattr(args, "identifiers", [])


def _report_missing(
    missing: dict[str, str], declined: list[str], total: int, args
) -> None:
    """
    Args:
        missing: the repositories that were not published, each full identifier with
            the name it has in the output.
        declined: the names of those that nobody said yes to.
        total: how many were selected.
        args: the parsed arguments, for the command that goes on.
    """
    if total == 1 or args.preview:
        return
    names = [*missing.values(), *declined]
    print(
        f"[ERROR] publish: {len(names)} of {total} were not published: "
        f"{', '.join(names)}. See above why.",
        file=sys.stderr,
    )
    if missing:
        options = ["--non-interactive"] if args.non_interactive else []
        if args.version_tag:
            options += ["--release", args.version_tag]
        print(
            f"Only these are left. Once that is solved, go on in {here()} with:\n"
            f"  pkgmgr publish {shlex.join([*missing, *options])}",
            file=sys.stderr,
        )


def _publish(args, repo: Repository, repo_dir: str, identifier: str) -> None:
    preview = getattr(args, "preview", False)
    can_ask = not getattr(args, "non_interactive", False)
    if in_bulk(args):
        ensure_chosen_project(
            repo, repo_dir, identifier, can_ask=can_ask, preview=preview
        )
    publish(
        repo=repo,
        repo_dir=repo_dir,
        version_tag=getattr(args, "version_tag", ""),
        preview=preview,
        interactive=can_ask,
        allow_prompt=can_ask,
    )


def handle_publish(args, ctx: CLIContext, selected: list[Repository]) -> None:
    """
    Args:
        args: the parsed ``pkgmgr publish`` arguments.
        ctx: the CLI context.
        selected: the repositories to build and upload.

    Raises:
        SystemExit: code 1 after every repository was attempted, when none was
            selected, one was named and is not cloned, has an unusable MIRRORS
            file, needed a yes that nobody gave, or could not be built or uploaded.
    """
    if not selected:
        fail_without_selection("publish", args)

    missing: dict[str, str] = {}
    declined: list[str] = []
    for repo in selected:
        identifier = get_repo_identifier(repo, ctx.all_repositories)
        repo_dir = resolve_repo_dir(ctx.repositories_base_dir, repo)

        if not os.path.isdir(repo_dir):
            print(f"[WARN] Skipping {identifier}: directory missing.")
            if args.identifiers:
                missing[full_identifier(repo)] = identifier
            continue

        print(f"[pkgmgr] Publishing repository {identifier}...")
        try:
            _publish(args, repo, repo_dir, identifier)
        except (RuntimeError, OSError) as exc:
            print(f"[ERROR] {identifier}: {exc}", file=sys.stderr)
            if isinstance(exc, ProjectNotChosenError):
                declined.append(identifier)
            else:
                missing[full_identifier(repo)] = identifier
    if missing or declined:
        _report_missing(missing, declined, len(selected), args)
        sys.exit(1)
