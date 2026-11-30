from __future__ import annotations

import os
import sys

from pkgmgr.actions.branch import close_branch
from pkgmgr.actions.repository.push import (
    push_branch,
    refuse_unsafe_config,
    sign_unpushed,
)
from pkgmgr.core.git import GitRunError
from pkgmgr.core.git.commands import add, commit, tag_annotated
from pkgmgr.core.git.queries import get_current_branch
from pkgmgr.core.repository.paths import resolve_repo_paths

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
    is_highest_version_tag,
    update_latest_tag,
)
from .package_name import resolve_package_name
from .prompts import confirm_proceed_release, should_delete_branch
from .retry import retry_release
from .versioning import bump_semver, determine_current_version


def _release_impl(
    pyproject_path: str = "pyproject.toml",
    changelog_path: str = "CHANGELOG.md",
    release_type: str = "patch",
    message: str | None = None,
    preview: bool = False,
    close: bool = False,
    force: bool = False,
    *,
    expect_tree: str | None,
) -> None:
    # Determine current branch early
    try:
        branch = get_current_branch() or "main"
    except GitRunError:
        branch = "main"
    print(f"Releasing on branch: {branch}")

    refuse_unsafe_config(".")
    # Pull BEFORE making any modifications
    ensure_clean_and_synced(preview=preview)
    ensure_head_tree(expect_tree)

    repo_root = os.path.dirname(os.path.abspath(pyproject_path))
    current_ver = determine_current_version(repo_root)
    new_ver = bump_semver(current_ver, release_type)
    new_ver_str = str(new_ver)
    new_tag = new_ver.to_tag(with_prefix=True)

    mode = "PREVIEW" if preview else "REAL"
    print(f"Release mode: {mode}")
    print(f"Current version: {current_ver}")
    print(f"New version:     {new_ver_str} ({release_type})")

    paths = resolve_repo_paths(repo_root)

    # --- Update versioned files ------------------------------------------------

    update_pyproject_version(pyproject_path, new_ver_str, preview=preview)

    changelog_message = update_changelog(
        changelog_path,
        new_ver_str,
        message=message,
        preview=preview,
    )

    update_flake_version(paths.flake_nix, new_ver_str, preview=preview)

    cargo_files = update_cargo_version(repo_root, new_ver_str, preview=preview)

    if paths.arch_pkgbuild:
        update_pkgbuild_version(paths.arch_pkgbuild, new_ver_str, preview=preview)
    else:
        print(
            "[INFO] No PKGBUILD found (packaging/arch/PKGBUILD or PKGBUILD). Skipping."
        )

    if paths.rpm_spec:
        update_spec_version(paths.rpm_spec, new_ver_str, preview=preview)
    else:
        print("[INFO] No RPM spec file found. Skipping spec version update.")

    effective_message: str | None = message
    if isinstance(changelog_message, str) and changelog_message.strip():
        effective_message = changelog_message.strip()

    package_name = resolve_package_name(paths)

    if paths.debian_changelog:
        update_debian_changelog(
            paths.debian_changelog,
            package_name=package_name,
            new_version=new_ver_str,
            message=effective_message,
            preview=preview,
        )
    else:
        print("[INFO] No debian changelog found. Skipping debian/changelog update.")

    if paths.rpm_spec:
        update_spec_changelog(
            spec_path=paths.rpm_spec,
            package_name=package_name,
            new_version=new_ver_str,
            message=effective_message,
            preview=preview,
        )

    # --- Git commit / tag / push ----------------------------------------------

    commit_msg = f"Release version {new_ver_str}"
    tag_msg = effective_message or commit_msg

    files_to_add = [
        pyproject_path,
        changelog_path,
        paths.flake_nix,
        paths.arch_pkgbuild,
        paths.rpm_spec,
        paths.debian_changelog,
        *cargo_files,
    ]
    existing_files = [
        p for p in files_to_add if isinstance(p, str) and p and os.path.exists(p)
    ]

    if preview:
        add(existing_files, preview=True)
        commit(commit_msg, all=True, preview=True)
        sign_unpushed(".", preview=True)
        tag_annotated(new_tag, tag_msg, preview=True)
        push_branch(".", [], sign=True, refs=(new_tag,), preview=True)

        if is_highest_version_tag(new_tag):
            update_latest_tag(new_tag, preview=True)
        else:
            print(
                f"[PREVIEW] Skipping 'latest' update (tag {new_tag} is not the highest)."
            )

        if close and branch not in ("main", "master"):
            if force:
                print(f"[PREVIEW] Would delete branch {branch} (forced).")
            else:
                print(
                    f"[PREVIEW] Would ask whether to delete branch {branch} after release."
                )
        return

    add(existing_files, preview=False)
    commit(commit_msg, all=True, preview=False)
    sign_unpushed(".", preview=False)
    tag_annotated(new_tag, tag_msg, preview=False)

    push_branch(".", [], sign=True, refs=(new_tag,), preview=False)

    # Update 'latest' only if this is the highest version tag
    try:
        if is_highest_version_tag(new_tag):
            update_latest_tag(new_tag, preview=False)
        else:
            print(
                f"[INFO] Skipping 'latest' update (tag {new_tag} is not the highest)."
            )
    except GitRunError as exc:
        print(f"[WARN] Failed to update floating 'latest' tag for {new_tag}: {exc}")
        print("'latest' tag was not updated.")

    print(f"Release {new_ver_str} completed.")

    if close:
        if branch in ("main", "master"):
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


def release(
    pyproject_path: str = "pyproject.toml",
    changelog_path: str = "CHANGELOG.md",
    release_type: str = "patch",
    message: str | None = None,
    preview: bool = False,
    force: bool = False,
    close: bool = False,
    retry: bool = False,
    *,
    expect_tree: str | None,
) -> None:
    if retry:
        ensure_head_tree(expect_tree)
        retry_release(pyproject_path=pyproject_path, preview=preview)
        return

    if preview:
        _release_impl(
            pyproject_path=pyproject_path,
            changelog_path=changelog_path,
            release_type=release_type,
            message=message,
            preview=True,
            close=close,
            force=force,
            expect_tree=expect_tree,
        )
        return

    # If force or non-interactive: no preview+confirmation step
    if force or (not sys.stdin.isatty()):
        _release_impl(
            pyproject_path=pyproject_path,
            changelog_path=changelog_path,
            release_type=release_type,
            message=message,
            preview=False,
            close=close,
            force=force,
            expect_tree=expect_tree,
        )
        return

    print("[INFO] Running preview before actual release...\n")
    _release_impl(
        pyproject_path=pyproject_path,
        changelog_path=changelog_path,
        release_type=release_type,
        message=message,
        preview=True,
        close=close,
        force=force,
        expect_tree=expect_tree,
    )

    if not confirm_proceed_release():
        print()
        return

    print("\n[INFO] Running REAL release...\n")
    _release_impl(
        pyproject_path=pyproject_path,
        changelog_path=changelog_path,
        release_type=release_type,
        message=message,
        preview=False,
        close=close,
        force=force,
        expect_tree=expect_tree,
    )
