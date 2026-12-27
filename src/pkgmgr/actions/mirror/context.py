from __future__ import annotations

import os
import sys
from collections.abc import Callable

from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

from .io import MirrorsFileError, load_config_mirrors, read_mirrors_file
from .types import MirrorMap, RepoMirrorContext, Repository, UnclearAddressError

Action = Callable[[Repository, RepoMirrorContext], bool]


def build_context(
    repo: Repository,
    repositories_base_dir: str,
    all_repos: list[Repository],
) -> RepoMirrorContext:
    """
    Build a RepoMirrorContext for a single repository.

    Raises:
        MirrorsFileError: Its MIRRORS file cannot be used.
    """
    identifier = get_repo_identifier(repo, all_repos)
    repo_dir = resolve_repo_dir(repositories_base_dir, repo)

    config_mirrors: MirrorMap = load_config_mirrors(repo)
    file_mirrors: MirrorMap = read_mirrors_file(repo_dir)

    return RepoMirrorContext(
        identifier=identifier,
        repo_dir=repo_dir,
        config_mirrors=config_mirrors,
        file_mirrors=file_mirrors,
    )


def for_each(
    repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    action: Action,
) -> bool:
    """
    Run an action for every repository, also after a failure.

    Args:
        repos: the repositories.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository.
        action: what to do with a repository and its mirrors; it returns
            whether everything was done.

    Returns:
        Whether everything was done for all of them.
    """
    done = True
    for repo in repos:
        try:
            context = build_context(repo, repositories_base_dir, all_repos)
            done = action(repo, context) and done
        except (GitBaseError, MirrorsFileError, UnclearAddressError) as exc:
            name = get_repo_identifier(repo, all_repos)
            print(f"[ERROR] {name}: {exc}", file=sys.stderr)
            done = False
        print()
    return done


def is_checkout(ctx: RepoMirrorContext) -> bool:
    return os.path.lexists(os.path.join(ctx.repo_dir, ".git"))
