from __future__ import annotations

from typing import Any

from pkgmgr.cli.context import CLIContext
from pkgmgr.core.repository.dir import get_repo_dir

Repository = dict[str, Any]


def resolve_repository_path(repository: Repository, ctx: CLIContext) -> str:
    """
    Args:
        repository: the repository entry.
        ctx: CLI context holding the repositories base directory.

    Returns:
        The entry's directory, else get_repo_dir(...) under the base
        directory.

    Raises:
        RuntimeError: when the context holds no base directory.
    """
    directory = repository.get("directory")
    if directory:
        return directory

    base_dir = getattr(ctx, "repositories_base_dir", None) or getattr(
        ctx, "repositories_dir", None
    )
    if not base_dir:
        raise RuntimeError(
            "Cannot resolve repositories base directory from context; "
            "expected ctx.repositories_base_dir or ctx.repositories_dir."
        )

    return get_repo_dir(base_dir, repository)
