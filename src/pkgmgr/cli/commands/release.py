from __future__ import annotations

import os
import sys
from typing import Any

from pkgmgr.actions.publish import publish as run_publish
from pkgmgr.actions.release import ReleaseOptions
from pkgmgr.actions.release import release as run_release
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.errors import USER_ERRORS, fail, fail_for, fail_without_selection
from pkgmgr.core.git import run
from pkgmgr.core.git.errors import GitNotRepositoryError, GitRunError
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.selected import has_explicit_selection

Repository = dict[str, Any]


def _at_cwd_checkout(args, selected: list[Repository]) -> list[Repository]:
    """
    Args:
      args: parsed CLI arguments.
      selected: the repositories dispatch picked.

    Returns:
      selected unchanged after an explicit selection or when it is empty; else
      each repository pointed at the current directory's git toplevel, so a
      release from a nested clone never commits in the configured main
      checkout.

    Raises:
      SystemExit: with code 1 when git sees no working copy in the current
        directory although it lies inside a configured repository, for
        example below a worktree whose registration is gone.

    """
    if has_explicit_selection(args) or not selected:
        return selected
    try:
        toplevel = run(["rev-parse", "--show-toplevel"])
    except GitNotRepositoryError:
        fail(
            f"release: git sees no working copy in the current directory "
            f"{os.getcwd()}; nothing was released. Change into the working "
            "copy to release, or pass the identifier of the repository.",
            1,
        )
    except GitRunError:
        return selected
    return [{**repo, "directory": toplevel} for repo in selected]


def release_at_cwd(args, ctx: CLIContext, selected: list[Repository]) -> None:
    """
    Args:
      args: parsed CLI arguments.
      ctx: the CLI context.
      selected: the repositories dispatch picked; without an explicit
        selection each is released in the current directory's checkout.

    """
    handle_release(args, ctx, _at_cwd_checkout(args, selected))


def _release_options(args) -> ReleaseOptions:
    return ReleaseOptions(
        pyproject_path="pyproject.toml",
        changelog_path="CHANGELOG.md",
        release_type=args.release_type or "patch",
        message=args.message or None,
        preview=getattr(args, "preview", False),
        force=getattr(args, "force", False),
        close=getattr(args, "close", False),
        retry=bool(getattr(args, "retry", False)),
        expect_tree=getattr(args, "expect_tree", None),
    )


def _resolve_repo_dir(ctx: CLIContext, repo: Repository, identifier: str) -> str | None:
    """
    Returns:
      The repository's existing directory, or None after a skip warning.
    """
    try:
        repo_dir = repo.get("directory") or get_repo_dir(
            ctx.repositories_base_dir, repo
        )
    except (AttributeError, KeyError, TypeError) as exc:
        print(
            f"[WARN] Skipping repository {identifier}: failed to resolve directory: {exc}"
        )
        return None

    if not os.path.isdir(repo_dir):
        print(f"[WARN] Skipping repository {identifier}: directory missing.")
        return None
    return repo_dir


def _require_release_type(args) -> None:
    """
    Args:
        args: the parsed ``pkgmgr release`` arguments.

    Raises:
        SystemExit: with code 2 when neither a release type nor --retry
            is given, before any repository is touched.
    """
    retry = bool(getattr(args, "retry", False))
    release_type = getattr(args, "release_type", None)
    if retry and release_type:
        print(
            f"[WARN] Ignoring the release type {release_type}: --retry "
            "raises no version.",
            file=sys.stderr,
        )
    if not retry and not release_type:
        fail(
            "release: no release type given; nothing was released. Give "
            "major, minor or patch before the identifiers, e.g. `pkgmgr "
            "release patch`, or --retry to finish a failed release.",
            2,
        )


def _release_repo(args, repo: Repository, repo_dir: str, identifier: str) -> None:
    """
    Args:
        args: the parsed ``pkgmgr release`` arguments.
        repo: the config entry of the repository.
        repo_dir: its working copy, where the release runs.
        identifier: its identifier, for the messages.

    Raises:
        SystemExit: with code 1 when the release or the publish refuses or
            fails; the message names the repository.
    """
    options = _release_options(args)
    action_label = "retry-release" if options.retry else "release"
    print(f"[pkgmgr] Running {action_label} for repository {identifier}...")

    cwd_before = os.getcwd()
    try:
        os.chdir(repo_dir)
        run_release(options)

        if not getattr(args, "no_publish", False):
            print(f"[pkgmgr] Running publish for repository {identifier}...")
            is_tty = sys.stdin.isatty()
            run_publish(
                repo=repo,
                repo_dir=repo_dir,
                preview=options.preview,
                interactive=is_tty,
                allow_prompt=is_tty,
            )
    except USER_ERRORS as error:
        fail_for(f"{action_label} of {identifier}", error)
    finally:
        os.chdir(cwd_before)


def handle_release(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Args:
        args: the parsed ``pkgmgr release`` arguments.
        ctx: the CLI context.
        selected: the repositories to release, in order.

    Raises:
        SystemExit: with code 1 when no repository is selected or a
            release fails, 2 when the release type is missing.
    """
    if not selected:
        fail_without_selection("release", args)

    if getattr(args, "list", False):
        print("[pkgmgr] Repositories that would be affected by this release:")
        for repo in selected:
            identifier = get_repo_identifier(repo, ctx.all_repositories)
            print(f"  - {identifier}")
        return

    _require_release_type(args)
    for repo in selected:
        identifier = get_repo_identifier(repo, ctx.all_repositories)
        repo_dir = _resolve_repo_dir(ctx, repo, identifier)
        if repo_dir is None:
            continue
        _release_repo(args, repo, repo_dir, identifier)
