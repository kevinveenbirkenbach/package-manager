from __future__ import annotations

from typing import Any

from pkgmgr.cli.context import CLIContext
from pkgmgr.core.repository.dir import resolve_repo_dir

Repository = dict[str, Any]


def resolve_repository_path(repository: Repository, ctx: CLIContext) -> str:
    """
    Args:
        repository: the repository entry.
        ctx: CLI context holding the repositories base directory.

    Returns:
        What resolve_repo_dir returns for the context's base directory.

    Raises:
        RuntimeError: when the entry has no `directory` and the context holds
            no base directory.
    """
    base_dir = getattr(ctx, "repositories_base_dir", None) or getattr(
        ctx, "repositories_dir", None
    )
    if not (base_dir or repository.get("directory")):
        raise RuntimeError(
            "Cannot resolve repositories base directory from context; "
            "expected ctx.repositories_base_dir or ctx.repositories_dir."
        )

    return resolve_repo_dir(base_dir, repository)
