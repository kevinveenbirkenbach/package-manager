from __future__ import annotations

import os
import sys
from functools import partial
from typing import Any

from pkgmgr.actions.publish import PublishError, pypi_target
from pkgmgr.actions.publish import publish as run_publish
from pkgmgr.actions.publish.git_tags import head_semver_tags
from pkgmgr.actions.release import ReleaseOptions
from pkgmgr.actions.release import release as run_release
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.selected import has_explicit_selection
from pkgmgr.core.version.semver import SemVer
from pkgmgr.core.version.source import read_changelog_version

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


def _ignored(options: ReleaseOptions, release_type: str | None) -> dict[str, str]:
    """
    Args:
      options: a retry or the last step of a prepared release.
      release_type: the kind of version, when one was given.

    Returns:
      What was given although it has no effect there, each with the reason.
    """
    ignored = {}
    if release_type:
        stage = "--retry" if options.retry else "--finish"
        ignored[f"release_type '{release_type}'"] = (
            f"{stage} releases the version that is there already."
        )
    if options.close:
        ignored["--close"] = (
            "a retry closes no branch. Run 'pkgmgr branch close' afterwards."
        )
    return ignored


def _release_type_usable(args, identifier: str) -> bool:
    options = _release_options(args)
    if options.retry or options.finish:
        for given, reason in _ignored(options, args.release_type).items():
            print(f"[WARN] Ignoring {given} for {identifier}: {reason}")
        return True
    if not args.release_type:
        print(
            f"[WARN] Skipping {identifier}: release_type is required unless --retry "
            "or --finish is set."
        )
        return False
    return True


def _require_version_here(repo_dir: str) -> None:
    """
    Args:
      repo_dir: the checkout of a version that was just tagged.

    Raises:
      PublishError: its package goes to PyPI, but the main branch has moved on
        since that version, so the checkout would build another one.
    """
    if not pypi_target(repo_dir):
        return
    tag = SemVer.parse(str(read_changelog_version(repo_dir))).to_tag()
    if tag not in head_semver_tags(cwd=repo_dir):
        raise PublishError(
            "the main branch has moved on since that version. Check it out before: "
            f"git switch --detach {tag}"
        )


def _publish_released(
    repo: Repository, repo_dir: str, identifier: str, options: ReleaseOptions
) -> None:
    """
    Args:
      repo: the released repository.
      repo_dir: its checkout.
      identifier: its name in the output.
      options: how it was released.

    Raises:
      PublishError: the release is done, but its package was not uploaded.
    """
    print(f"[pkgmgr] Running publish for repository {identifier}...")
    is_tty = sys.stdin.isatty()
    try:
        if options.finish and not options.preview:
            _require_version_here(repo_dir)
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
      SystemExit: code 1 after every repository was attempted, when one was
        declined or failed, lacks a release type, has an unusable MIRRORS file,
        was named and is not cloned, was released but not published, or kept the
        branch that --close was to close; code 2 before the first one when the
        options do not fit together.
    """
    misfit = _misfit(_release_options(args))
    if misfit:
        print(f"[pkgmgr] release: {misfit}.", file=sys.stderr)
        sys.exit(2)

    if len(selected) == 0:
        print(
            f"[pkgmgr] release: {_unmatched(args)} matches no configured "
            "repository; nothing was released.",
            file=sys.stderr,
        )
        sys.exit(1)

    if getattr(args, "list", False):
        _list_affected(ctx, selected)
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
