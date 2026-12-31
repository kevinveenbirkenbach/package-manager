from __future__ import annotations

import os
import sys
from dataclasses import replace
from functools import partial
from typing import Any

from pkgmgr.actions.publish import (
    PublishError,
    ensure_chosen_project,
    pypi_target,
)
from pkgmgr.actions.publish import publish as run_publish
from pkgmgr.actions.publish.git_tags import head_semver_tags
from pkgmgr.actions.release import ReleaseInterruptedError, ReleaseOptions
from pkgmgr.actions.release import release as run_release
from pkgmgr.actions.release.closing import retry_command
from pkgmgr.actions.release.git_ops import git_here
from pkgmgr.cli.commands.publish import in_bulk
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import INTERRUPTED, fail, fail_without_selection
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.signed_state import followed_keys
from pkgmgr.core.text import visible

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
        prepare=bool(getattr(args, "prepare", False)),
        finish=bool(getattr(args, "finish", False)),
        no_publish=bool(getattr(args, "no_publish", False)),
    )


def _misfit(options: ReleaseOptions) -> str | None:
    """
    Args:
      options: what was asked for.

    Returns:
      Why the options do not fit together, None when they do.
    """
    if (options.prepare or options.finish) and options.close:
        return "--close has no use here, merging the pull request closes the branch"
    if options.prepare and options.expect_tree:
        return "--prepare releases nothing yet, --expect-tree belongs to --finish"
    if options.finish and options.message:
        return "--finish takes the text from CHANGELOG.md, leave --message out"
    return None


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


def _require_release_type(options: ReleaseOptions, release_type: str | None) -> None:
    """
    Args:
      options: what was asked for.
      release_type: the kind of version, when one was given.

    Raises:
      SystemExit: with code 2 when a new version is asked for without its kind,
        before any repository is touched.
    """
    if release_type and (options.retry or options.finish):
        stage = "--retry" if options.retry else "--finish"
        print(
            f"[WARN] Ignoring release_type '{release_type}': {stage} releases the "
            "version that is there already.",
            file=sys.stderr,
        )
    elif not (release_type or options.retry or options.finish):
        fail(
            "release: no release type given; nothing was released. Give major, "
            "minor or patch before the identifiers, for example `pkgmgr release "
            "patch`. Only --retry and --finish go without one.",
            2,
        )


def _require_version_here(repo_dir: str, tag: str) -> None:
    """
    Args:
      repo_dir: the checkout of a version that was just tagged, where the
        release runs.
      tag: its tag.

    Raises:
      PublishError: its package goes to PyPI, but another commit is checked out,
        so nothing or another version would be uploaded.
    """
    if pypi_target(repo_dir) and tag not in head_semver_tags(cwd=repo_dir):
        raise PublishError(
            f"another commit than {tag} is checked out. Check it out before: "
            f"{git_here()} switch --detach {tag}"
        )


def _publish_released(
    args,
    repo: Repository,
    repo_dir: str,
    identifier: str,
    tag: str,
) -> None:
    """
    Args:
      args: parsed CLI arguments.
      repo: the released repository.
      repo_dir: its checkout.
      identifier: its name in the output.
      tag: its version tag.

    Raises:
      PublishError: the release is done, but its package was not uploaded.
      ReleaseInterruptedError: the same after Ctrl-C.
    """
    options = _release_options(args)
    print(f"[pkgmgr] Running publish for repository {identifier}...")
    is_tty = sys.stdin.isatty()
    kept = " and its branch stays" if options.close else ""
    left = f"The release is done{kept}, but it was not published. Repeat that with "
    again = "pkgmgr publish"
    try:
        if not options.preview:
            _require_version_here(repo_dir, tag)
        if options.close:
            again = retry_command(tag, options)
        if (options.retry or options.finish) and in_bulk(args):
            ensure_chosen_project(
                repo, repo_dir, identifier, can_ask=True, preview=options.preview
            )
        run_publish(
            repo=repo,
            repo_dir=repo_dir,
            preview=options.preview,
            interactive=is_tty,
            allow_prompt=is_tty,
        )
    except (RuntimeError, OSError) as exc:
        way = f"{left}'{again}' in {visible(repo_dir)}."
        raise PublishError(f"{way} Reason: {exc}") from exc
    except KeyboardInterrupt as exc:
        if options.preview:
            raise
        way = f"{left}'{again}' in {visible(repo_dir)}."
        raise ReleaseInterruptedError(way) from exc


def _release_repo(args, repo: Repository, repo_dir: str, identifier: str) -> bool:
    """
    Returns:
      Whether everything asked for was done; False with a message when the user
      declined after the preview, when its MIRRORS file cannot be used, which is
      found out before anything changes, when a step of the release failed, when
      the package could not be uploaded, or when --close kept the branch.
    """
    options = replace(_release_options(args), pinned=tuple(followed_keys(repo)))
    action_label = "retry-release" if options.retry else "release"
    print(f"[pkgmgr] Running {action_label} for repository {identifier}...")

    publish = partial(_publish_released, args, repo, repo_dir, identifier)
    cwd_before = os.getcwd()
    try:
        if not options.no_publish:
            pypi_target(repo_dir)
        os.chdir(repo_dir)
        run_release(options, None if options.no_publish else publish)
    except (RuntimeError, OSError) as exc:
        print(f"[ERROR] {action_label} of {identifier}: {exc}", file=sys.stderr)
        return False
    except ReleaseInterruptedError as exc:
        fail(f"{action_label} of {identifier}: interrupted. {exc}", INTERRUPTED)
    finally:
        os.chdir(cwd_before)
    return True


def _list_affected(ctx: CLIContext, selected: list[Repository]) -> None:
    print("[pkgmgr] Repositories that would be affected by this release:")
    for repo in selected:
        print(f"  - {get_repo_identifier(repo, ctx.all_repositories)}")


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
      SystemExit: code 1 when no repository is selected, or after every one was
        attempted, when one was declined or failed, has an unusable MIRRORS file,
        was named and is not cloned, was released but not published, or kept the
        branch that --close was to close; code 2 before the first one when the
        options do not fit together or the release type is missing.
    """
    options = _release_options(args)
    misfit = _misfit(options)
    if misfit:
        fail(f"release: {misfit}.", 2)
    if len(selected) == 0:
        fail_without_selection("release", args)

    if getattr(args, "list", False):
        _list_affected(ctx, selected)
        return

    _require_release_type(options, args.release_type)
    done = True
    for repo in selected:
        identifier = get_repo_identifier(repo, ctx.all_repositories)
        repo_dir = _resolve_repo_dir(ctx, repo, identifier)
        if repo_dir is None:
            done &= not getattr(args, "identifiers", [])
        else:
            done &= _release_repo(args, repo, repo_dir, identifier)
    if not done:
        sys.exit(1)
