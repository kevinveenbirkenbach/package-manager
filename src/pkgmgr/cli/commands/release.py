from __future__ import annotations

import os
import sys
from dataclasses import dataclass, replace
from functools import partial
from typing import Any

from pkgmgr.actions.publish import (
    PublishError,
    ensure_chosen_project,
    ensure_chosen_target,
    publish_tag,
    pypi_target,
)
from pkgmgr.actions.publish import publish as run_publish
from pkgmgr.actions.publish.git_tags import head_semver_tags, publish_command
from pkgmgr.actions.release import ReleaseInterruptedError, ReleaseOptions
from pkgmgr.actions.release import release as run_release
from pkgmgr.actions.release.closing import retry_command
from pkgmgr.actions.release.git_ops import git_here
from pkgmgr.cli.commands.publish import in_bulk
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.output.errors import INTERRUPTED, fail, fail_without_selection
from pkgmgr.core.credentials.resolver import ResolutionOptions
from pkgmgr.core.git.errors import GitNotRepositoryError
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.signed_state import followed_keys
from pkgmgr.core.text import visible

Repository = dict[str, Any]


@dataclass(frozen=True)
class _Released:
    """
    Attributes:
      repo: a repository that is released.
      repo_dir: its checkout.
      identifier: its name in the output.
      asks: whether a project that the config does not name needs a yes before the
        upload.
    """

    repo: Repository
    repo_dir: str
    identifier: str
    asks: bool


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
        version_tag=getattr(args, "version_tag", ""),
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
    if options.version_tag and not options.retry:
        return "--release names a version that is there, which only --retry takes"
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


def _is_from_tag(repo_dir: str, tag: str, options: ReleaseOptions) -> bool:
    """
    Args:
      repo_dir: the checkout where the release ran.
      tag: the version tag that is out.
      options: how it was released.

    Returns:
      Whether the files of the tag go out whatever is checked out, as after
      --finish; not without a repository, which publish itself reports.

    Raises:
      PublishError: as _require_version_here raises it for every other release,
        which works on the commit that is checked out.
    """
    if options.preview:
        return False
    if not options.finish:
        _require_version_here(repo_dir, tag)
        return False
    try:
        head_semver_tags(cwd=repo_dir)
    except GitNotRepositoryError:
        return False
    return True


def _again(repo_dir: str, tag: str, options: ReleaseOptions) -> str:
    """
    Args:
      repo_dir: the checkout where the release ran.
      tag: the version tag that is out.
      options: how it was released.

    Returns:
      The commands that upload it later, with the quotes between them.
    """
    if options.close:
        return retry_command(tag, options)
    publish = publish_command(tag, repo_dir)
    try:
        is_here = not options.finish or tag in head_semver_tags(cwd=repo_dir)
    except RuntimeError:
        is_here = True
    return publish if is_here else f"{git_here()} switch --detach {tag}' and '{publish}"


def _publish_from_tag(released: _Released, tag: str) -> None:
    """
    Args:
      released: the repository, whose checkout can have other files than the tag.
      tag: its version tag, whose MIRRORS file counts.

    Raises:
      RuntimeError: nothing was uploaded.
    """
    repo, repo_dir = released.repo, released.repo_dir
    target = pypi_target(repo_dir, f"refs/tags/{tag}")
    if target is None:
        print(f"[INFO] No PyPI mirror found in {tag}. Skipping publish.")
        return
    if released.asks:
        ensure_chosen_target(
            repo, target, released.identifier, can_ask=True, preview=False
        )
    print(f"[INFO] Publishing {target.project} from the files of {tag}")
    is_tty = sys.stdin.isatty()
    options = ResolutionOptions(
        interactive=is_tty, allow_prompt=is_tty, save_prompt_token_to_keyring=True
    )
    publish_tag(target, tag, repo_dir, options)


def _preview_publish(released: _Released, tag: str, commit: str) -> None:
    """
    Args:
      released: the repository of a release that is only shown.
      tag: the version tag that it would get.
      commit: the one whose MIRRORS file names the project, empty for the checkout.
    """
    target = pypi_target(released.repo_dir, commit)
    if target is None:
        print("[INFO] No PyPI mirror found. Skipping publish.")
        return
    if released.asks:
        ensure_chosen_target(
            released.repo, target, released.identifier, can_ask=False, preview=True
        )
    project = f"{target.project} on {target.host}"
    print(f"[PREVIEW] Would build {tag} and upload it to {project}.")


def _publish_here(released: _Released, tag: str, preview: bool) -> None:
    """
    Args:
      released: the repository, with the released commit checked out.
      tag: its version tag.
      preview: only print what would be done.
    """
    repo, repo_dir = released.repo, released.repo_dir
    if released.asks:
        ensure_chosen_project(
            repo, repo_dir, released.identifier, can_ask=True, preview=preview
        )
    is_tty = sys.stdin.isatty()
    run_publish(
        repo=repo,
        repo_dir=repo_dir,
        version_tag=tag,
        preview=preview,
        interactive=is_tty,
        allow_prompt=is_tty,
    )


def _publish_released(
    options: ReleaseOptions, released: _Released, tag: str, previewed: str = ""
) -> None:
    """
    Args:
      options: how it was released.
      released: the repository.
      tag: its version tag.
      previewed: the commit that a preview would give the tag, empty when the tag
        is there.

    Raises:
      PublishError: the release is done, but its package was not uploaded.
      ReleaseInterruptedError: the same after Ctrl-C.
    """
    repo_dir = released.repo_dir
    print(f"[pkgmgr] Running publish for repository {released.identifier}...")
    if options.preview and previewed:
        _preview_publish(released, tag, previewed if options.finish else "")
        return
    kept = " and its branch stays" if options.close else ""
    left = f"The release is done{kept}, but it was not published. Repeat that with "
    again = publish_command(tag, repo_dir)
    try:
        from_tag = _is_from_tag(repo_dir, tag, options)
        again = _again(repo_dir, tag, options)
        if from_tag:
            _publish_from_tag(released, tag)
        else:
            _publish_here(released, tag, options.preview)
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
      declined after the preview, when its MIRRORS file cannot be used or names
      another project than its pyproject.toml, which is found out before there is
      a tag, when a step of the release failed, when the package could not be
      uploaded, or when --close kept the branch.
    """
    options = replace(_release_options(args), pinned=tuple(followed_keys(repo)))
    action_label = "retry-release" if options.retry else "release"
    print(f"[pkgmgr] Running {action_label} for repository {identifier}...")

    asks = (options.retry or options.finish) and in_bulk(args)
    released = _Released(repo, repo_dir, identifier, asks)
    publish = partial(_publish_released, options, released)
    cwd_before = os.getcwd()
    try:
        if not (options.no_publish or options.finish):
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
