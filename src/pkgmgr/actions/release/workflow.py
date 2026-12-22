from __future__ import annotations

import io
import os
import sys
from contextlib import redirect_stdout
from dataclasses import dataclass, replace

from pkgmgr.actions.branch import close_branch
from pkgmgr.actions.repository.push import (
    push_branch,
    refuse_unsafe_config,
    sign_unpushed,
)
from pkgmgr.core.git import GitRunError
from pkgmgr.core.git.commands import add, commit, tag_annotated
from pkgmgr.core.git.queries import get_current_branch
from pkgmgr.core.repository.paths import RepoPaths, resolve_repo_paths

from .files import (
    update_cargo_version,
    update_changelog,
    update_debian_changelog,
    update_flake_version,
    update_pkgbuild_version,
    update_pyproject_version,
    update_spec_changelog,
    update_spec_version,
)
from .git_ops import (
    ensure_clean_and_synced,
    ensure_head_tree,
    ensure_inputs_tracked,
    is_highest_version_tag,
    update_latest_tag,
)
from .options import ReleaseOptions
from .package_name import resolve_package_name
from .prompts import confirm_proceed_release, should_delete_branch
from .retry import retry_release
from .versioning import bump_semver, determine_current_version

MAIN_BRANCHES = ("main", "master")
CARGO_FILES = ("Cargo.toml", "Cargo.lock")


@dataclass(frozen=True)
class _Prepared:
    branch: str
    version: str
    tag: str
    tag_message: str
    files: list[str]


def _current_branch() -> str:
    try:
        return get_current_branch() or "main"
    except GitRunError:
        return "main"


def _existing(files: list[str | None]) -> list[str]:
    return [p for p in files if isinstance(p, str) and p and os.path.exists(p)]


def _release_files(
    options: ReleaseOptions, paths: RepoPaths, extra: list[str]
) -> list[str]:
    return _existing(
        [
            options.pyproject_path,
            options.changelog_path,
            paths.flake_nix,
            paths.arch_pkgbuild,
            paths.rpm_spec,
            paths.debian_changelog,
            *extra,
        ]
    )


def _next_version(options: ReleaseOptions, repo_root: str):
    current_ver = determine_current_version(repo_root)
    new_ver = bump_semver(current_ver, options.release_type)
    print(f"Release mode: {'PREVIEW' if options.preview else 'REAL'}")
    print(f"Current version: {current_ver}")
    print(f"New version:     {new_ver} ({options.release_type})")
    return current_ver, new_ver


def _update_packaging_versions(paths: RepoPaths, version: str, preview: bool) -> None:
    if paths.arch_pkgbuild:
        update_pkgbuild_version(paths.arch_pkgbuild, version, preview=preview)
    else:
        print(
            "[INFO] No PKGBUILD found (packaging/arch/PKGBUILD or PKGBUILD). Skipping."
        )

    if paths.rpm_spec:
        update_spec_version(paths.rpm_spec, version, preview=preview)
    else:
        print("[INFO] No RPM spec file found. Skipping spec version update.")


def _update_packaging_changelogs(
    paths: RepoPaths, version: str, message: str | None, preview: bool
) -> None:
    package_name = resolve_package_name(paths)

    if paths.debian_changelog:
        update_debian_changelog(
            paths.debian_changelog,
            package_name=package_name,
            new_version=version,
            message=message,
            preview=preview,
        )
    else:
        print("[INFO] No debian changelog found. Skipping debian/changelog update.")

    if paths.rpm_spec:
        update_spec_changelog(
            spec_path=paths.rpm_spec,
            package_name=package_name,
            new_version=version,
            message=message,
            preview=preview,
        )


def _update_files(
    options: ReleaseOptions,
    repo_root: str,
    paths: RepoPaths,
    version: str,
    current: str,
) -> tuple[str | None, list[str]]:
    """
    Args:
      options: the release to run.
      repo_root: the repository directory.
      paths: the packaging files of the repository.
      version: the version to release.
      current: the version the project has now.

    Returns:
      The effective release message and the Cargo files that were updated.
    """
    preview = options.preview
    changelog_message = update_changelog(
        options.changelog_path,
        version,
        message=options.message,
        preview=preview,
    )
    update_pyproject_version(options.pyproject_path, version, preview=preview)
    update_flake_version(paths.flake_nix, version, preview=preview, current=current)
    cargo_files = update_cargo_version(repo_root, version, preview=preview)
    _update_packaging_versions(paths, version, preview)

    message = options.message
    if isinstance(changelog_message, str) and changelog_message.strip():
        message = changelog_message.strip()

    _update_packaging_changelogs(paths, version, message, preview)
    return message, cargo_files


def _rehearse(options: ReleaseOptions, *update: object) -> None:
    """
    Args:
      options: the release to run.
      update: the further arguments of _update_files.

    Raises:
      Exception: what a file update would raise, before any file is
        written. Only then is the output of the rehearsal shown.
    """
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            _update_files(replace(options, preview=True), *update)
    except BaseException:
        print(out.getvalue(), end="")
        raise


def _prepare(options: ReleaseOptions, branch: str) -> _Prepared:
    repo_root = os.path.dirname(os.path.abspath(options.pyproject_path))
    paths = resolve_repo_paths(repo_root)
    cargo_inputs = [os.path.join(repo_root, name) for name in CARGO_FILES]
    ensure_inputs_tracked(
        options.expect_tree, _release_files(options, paths, cargo_inputs)
    )
    current_ver, new_ver = _next_version(options, repo_root)
    version = str(new_ver)
    update = (repo_root, paths, version, str(current_ver))
    if not options.preview:
        _rehearse(options, *update)
    message, cargo_files = _update_files(options, *update)
    return _Prepared(
        branch=branch,
        version=version,
        tag=new_ver.to_tag(with_prefix=True),
        tag_message=message or f"Release version {version}",
        files=_release_files(options, paths, cargo_files),
    )


def _commit_tag_push(prepared: _Prepared, preview: bool) -> None:
    add(prepared.files, preview=preview)
    commit(f"Release version {prepared.version}", all=True, preview=preview)
    sign_unpushed(".", preview=preview)
    tag_annotated(prepared.tag, prepared.tag_message, preview=preview)
    push_branch(".", [], sign=True, refs=(prepared.tag,), preview=preview)


def _finish_preview(prepared: _Prepared, options: ReleaseOptions) -> None:
    tag = prepared.tag
    if is_highest_version_tag(tag):
        update_latest_tag(tag, preview=True)
    else:
        print(f"[PREVIEW] Skipping 'latest' update (tag {tag} is not the highest).")

    branch = prepared.branch
    if options.close and branch not in MAIN_BRANCHES:
        if options.force:
            print(f"[PREVIEW] Would delete branch {branch} (forced).")
        else:
            print(
                f"[PREVIEW] Would ask whether to delete branch {branch} after release."
            )


def _move_latest(tag: str) -> None:
    try:
        if is_highest_version_tag(tag):
            update_latest_tag(tag, preview=False)
        else:
            print(f"[INFO] Skipping 'latest' update (tag {tag} is not the highest).")
    except GitRunError as exc:
        print(f"[WARN] Failed to update floating 'latest' tag for {tag}: {exc}")
        print("'latest' tag was not updated.")


def _close_released_branch(branch: str, force: bool) -> None:
    if branch in MAIN_BRANCHES:
        print(
            f"[INFO] close=True but current branch is {branch}; skipping branch deletion."
        )
        return

    if not should_delete_branch(force=force):
        print(f"[INFO] Branch deletion declined. Keeping branch {branch}.")
        return

    print(f"[INFO] Deleting branch {branch} after successful release...")
    try:
        close_branch(name=branch, base_branch="main", cwd=".")
    except (RuntimeError, GitRunError) as exc:
        print(f"[WARN] Failed to close branch {branch} automatically: {exc}")


def _release_impl(options: ReleaseOptions) -> None:
    branch = _current_branch()
    print(f"Releasing on branch: {branch}")

    refuse_unsafe_config(".")
    ensure_clean_and_synced(preview=options.preview)
    ensure_head_tree(options.expect_tree)

    prepared = _prepare(options, branch)
    _commit_tag_push(prepared, options.preview)

    if options.preview:
        _finish_preview(prepared, options)
        return

    _move_latest(prepared.tag)
    print(f"Release {prepared.version} completed.")

    if options.close:
        _close_released_branch(branch, options.force)


def release(options: ReleaseOptions) -> bool:
    """
    Args:
      options: what to release and how.

    Returns:
      False when the user declined the release after its preview, else True.
    """
    if options.retry:
        ensure_head_tree(options.expect_tree)
        retry_release(pyproject_path=options.pyproject_path, preview=options.preview)
        return True

    if options.preview or options.force or not sys.stdin.isatty():
        _release_impl(options)
        return True

    print("[INFO] Running preview before actual release...\n")
    _release_impl(replace(options, preview=True))

    if not confirm_proceed_release():
        print()
        return False

    print("\n[INFO] Running REAL release...\n")
    _release_impl(options)
    return True
