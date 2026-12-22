from __future__ import annotations

import os
from typing import Any

from pkgmgr.actions.publish import publish
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.errors import USER_ERRORS, fail_for, fail_without_selection
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

Repository = dict[str, Any]


def handle_publish(args, ctx: CLIContext, selected: list[Repository]) -> None:
    """
    Args:
        args: the parsed ``pkgmgr publish`` arguments.
        ctx: the CLI context.
        selected: the repositories to build and upload.

    Raises:
        SystemExit: with code 1 when no repository is selected or a build
            or upload fails; the repositories after it are not published.
    """
    if not selected:
        fail_without_selection("publish", args)

    for repo in selected:
        identifier = get_repo_identifier(repo, ctx.all_repositories)
        repo_dir = repo.get("directory") or get_repo_dir(
            ctx.repositories_base_dir, repo
        )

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
        except USER_ERRORS as error:
            fail_for(f"publish of {identifier}", error)
