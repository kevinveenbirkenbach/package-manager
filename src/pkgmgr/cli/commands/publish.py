from __future__ import annotations

import os
import sys
from typing import Any

from pkgmgr.actions.mirror.io import MirrorsFileError
from pkgmgr.actions.publish import PublishError, publish
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import fail_without_selection
from pkgmgr.cli.selection import lacks_named_checkout
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

Repository = dict[str, Any]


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

    done = True
    for repo in selected:
        identifier = get_repo_identifier(repo, ctx.all_repositories)
        repo_dir = resolve_repo_dir(ctx.repositories_base_dir, repo)

        if not os.path.isdir(repo_dir):
            print(f"[WARN] Skipping {identifier}: directory missing.")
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
        except (GitBaseError, MirrorsFileError, PublishError) as exc:
            print(f"[ERROR] {identifier}: {exc}", file=sys.stderr)
            done = False
    if not done or lacks_named_checkout(args, ctx, selected):
        sys.exit(1)
