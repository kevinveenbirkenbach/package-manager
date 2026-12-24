from __future__ import annotations

import os
import shlex
import sys
from typing import Any

from pkgmgr.actions.publish import publish
from pkgmgr.actions.release.git_ops import here
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail_without_selection
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import full_identifier, get_repo_identifier

Repository = dict[str, Any]


def _report_missing(missing: dict[str, str], total: int, args) -> None:
    """
    Args:
        missing: the repositories that were not published, each full identifier with
            the name it has in the output.
        total: how many were selected.
        args: the parsed arguments, for the command that goes on.
    """
    if total == 1 or args.preview:
        return
    asking = ["--non-interactive"] if args.non_interactive else []
    print(
        f"[ERROR] publish: {len(missing)} of {total} were not published: "
        f"{', '.join(missing.values())}. Once that is solved, go on in {here()} with:\n"
        f"  pkgmgr publish {shlex.join([*missing, *asking])}",
        file=sys.stderr,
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
            file, or could not be built or uploaded.
    """
    if not selected:
        fail_without_selection("publish", args)

    missing: dict[str, str] = {}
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
            publish(
                repo=repo,
                repo_dir=repo_dir,
                preview=getattr(args, "preview", False),
                interactive=not getattr(args, "non_interactive", False),
                allow_prompt=not getattr(args, "non_interactive", False),
            )
        except (RuntimeError, OSError) as exc:
            print(f"[ERROR] {identifier}: {exc}", file=sys.stderr)
            missing[full_identifier(repo)] = identifier
    if missing:
        _report_missing(missing, len(selected), args)
        sys.exit(1)
