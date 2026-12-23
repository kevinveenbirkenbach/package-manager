from __future__ import annotations

import os
import sys
from functools import partial
from typing import Any

from pkgmgr.actions.publish import PublishError, pypi_target
from pkgmgr.actions.publish import publish as run_publish
from pkgmgr.actions.release import ReleaseOptions
from pkgmgr.actions.release import release as run_release
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.selected import has_explicit_selection

Repository = dict[str, Any]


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
        repo_dir = resolve_repo_dir(ctx.repositories_base_dir, repo)
    except (AttributeError, KeyError, TypeError) as exc:
        print(
            f"[WARN] Skipping repository {identifier}: failed to resolve directory: {exc}"
        )
        return None

    if not os.path.isdir(repo_dir):
        print(f"[WARN] Skipping repository {identifier}: directory missing.")
        return None
    return repo_dir


def _release_type_usable(args, identifier: str) -> bool:
    retry = bool(getattr(args, "retry", False))
    if retry and args.release_type:
        print(
            f"[WARN] Ignoring release_type '{args.release_type}' for {identifier} — --retry skips version bumps."
        )
    if retry and getattr(args, "close", False):
        print(
            f"[WARN] Ignoring --close for {identifier}: a retry closes no branch. "
            "Run 'pkgmgr branch close' afterwards."
        )
    if not retry and not args.release_type:
        print(
            f"[WARN] Skipping {identifier}: release_type is required unless --retry is set."
        )
        return False
    return True


def _publish_released(
    repo: Repository, repo_dir: str, identifier: str, options: ReleaseOptions
) -> None:
    """
    Args:
      repo: the released repository.
      repo_dir: its checkout, whose HEAD has the version tag.
      identifier: its name in the output.
      options: how it was released.

    Raises:
      PublishError: the release is done, but its package was not uploaded.
    """
    print(f"[pkgmgr] Running publish for repository {identifier}...")
    is_tty = sys.stdin.isatty()
    try:
        run_publish(
            repo=repo,
            repo_dir=repo_dir,
            preview=options.preview,
            interactive=is_tty,
            allow_prompt=is_tty,
        )
    except RuntimeError as exc:
        kept = " and its branch stays" if options.close else ""
        raise PublishError(
            f"The release is done{kept}, but it was not published. Repeat that with "
            f"'pkgmgr publish' in {repo_dir}. Reason: {exc}"
        ) from exc


def _release_repo(args, repo: Repository, repo_dir: str, identifier: str) -> bool:
    """
    Returns:
      Whether everything asked for was done; False with a message when the user
      declined after the preview, when its MIRRORS file cannot be used, which is
      found out before anything changes, when a step of the release failed, when
      the package could not be uploaded, or when --close kept the branch.
    """
    options = _release_options(args)
    action_label = "retry-release" if options.retry else "release"
    print(f"[pkgmgr] Running {action_label} for repository {identifier}...")

    publish = partial(_publish_released, repo, repo_dir, identifier, options)
    publishes = not getattr(args, "no_publish", False)
    cwd_before = os.getcwd()
    try:
        if publishes:
            pypi_target(repo_dir)
        os.chdir(repo_dir)
        run_release(options, publish if publishes else None)
    except RuntimeError as exc:
        print(f"[pkgmgr] {identifier}: {exc}", file=sys.stderr)
        return False
    finally:
        os.chdir(cwd_before)
    return True


def _unmatched(args) -> str:
    """
    Args:
      args: parsed CLI arguments.

    Returns:
      The selection that picked no repository: the identifiers, the explicit
      filters, or the current directory.
    """
    identifiers = getattr(args, "identifiers", [])
    if identifiers:
        return ", ".join(identifiers)
    if has_explicit_selection(args):
        return "the selection"
    return f"the current directory {os.getcwd()}"


def handle_release(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Args:
      args: parsed CLI arguments.
      ctx: the CLI context.
      selected: the repositories to release.

    Raises:
      SystemExit: code 1 after every repository was attempted, when one was
        declined or failed, lacks a release type, has an unusable MIRRORS file,
        was named and is not cloned, was released but not published, or kept the
        branch that --close was to close.
    """
    if not selected:
        print(
            f"[pkgmgr] release: {_unmatched(args)} matches no configured "
            "repository; nothing was released.",
            file=sys.stderr,
        )
        sys.exit(1)

    if getattr(args, "list", False):
        print("[pkgmgr] Repositories that would be affected by this release:")
        for repo in selected:
            identifier = get_repo_identifier(repo, ctx.all_repositories)
            print(f"  - {identifier}")
        return

    done = True
    for repo in selected:
        identifier = get_repo_identifier(repo, ctx.all_repositories)
        repo_dir = _resolve_repo_dir(ctx, repo, identifier)
        if repo_dir is None:
            done &= not getattr(args, "identifiers", [])
        elif not _release_type_usable(args, identifier):
            done = False
        else:
            done &= _release_repo(args, repo, repo_dir, identifier)
    if not done:
        sys.exit(1)
