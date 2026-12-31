from __future__ import annotations

import io
import os
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from dataclasses import dataclass, replace

from pkgmgr.actions.repository._trusted import push_remote
from pkgmgr.actions.repository.guards.closed_main import refuse_closed_main
from pkgmgr.actions.repository.push import refuse_unsafe_config, sign_unpushed
from pkgmgr.core.git import run
from pkgmgr.core.git.commands import tag_annotated
from pkgmgr.core.git.queries import list_remotes
from pkgmgr.core.repository.package_name import resolve_package_name
from pkgmgr.core.repository.paths import RepoPaths
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import SemVer, extract_semver_from_tags
from pkgmgr.core.version.source import read_changelog_version

from .closing import (
    Released,
    close_released_branch,
    current_branch,
    preview_closing,
    refuse_closed_target,
    released_branch,
)
from .files import (
    ask_changelog_text,
    update_cargo_version,
    update_changelog,
    update_debian_changelog,
    update_flake_version,
    update_pkgbuild_version,
    update_pyproject_version,
    update_spec_changelog,
    update_spec_version,
    version_module,
)
from .finish import finish_release, sync_main
from .git_ops import (
    MAIN_BRANCHES,
    counted_tags,
    ensure_clean_and_synced,
    ensure_inputs_tracked,
    ensure_no_edits,
    ensure_tree,
    fetch_origin,
    local_tags,
    pathspecs,
    release_subject,
    released_tags,
    tagging,
)
from .options import ReleaseOptions
from .prompts import confirm_proceed_release
from .push import push_release, retry_release
from .undo import Undo, taken_back
from .versioning import (
    behind_links,
    bump_semver,
    deleted_version_files,
    determine_current_version,
    ensure_inside,
    ensure_named_tracked,
    ensure_no_links,
    ensure_writable,
    release_files,
    release_paths,
    without_ignored,
)

CARGO_FILES = ("Cargo.toml", "Cargo.lock")


class ReleaseCancelledError(RuntimeError):
    pass


@dataclass(frozen=True)
class _Prepared:
    version: str
    tag: str
    tag_message: str
    files: list[str]


def _next_version(options: ReleaseOptions, repo_root: str) -> SemVer:
    """
    Args:
      options: the release to run.
      repo_root: the repository directory.

    Returns:
      The version it makes.

    Raises:
      RuntimeError: it is not the one that somebody said yes to.
    """
    if options.prepare:
        tags, here = released_tags(), {}
    else:
        tags = counted_tags(current_branch(), preview=options.preview)
        here = local_tags()
    current_ver = determine_current_version(repo_root, tags)
    new_ver = bump_semver(current_ver, options.release_type)
    while new_ver.to_tag() in here:
        print(f"[INFO] {new_ver.to_tag()} is here already, so it takes a later one.")
        new_ver = bump_semver(new_ver, options.release_type)
    if options.confirmed not in (None, new_ver.to_tag()):
        raise RuntimeError(
            f"The next version is {new_ver.to_tag()} by now, not {options.confirmed} as "
            "in the preview, because the server has something new. Nothing was "
            "released. Repeat it to see the new one."
        )
    print(f"Release mode: {'PREVIEW' if options.preview else 'REAL'}")
    print(f"Current version: {current_ver}")
    print(f"New version:     {new_ver} ({options.release_type})")
    return new_ver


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
    package_name = visible(resolve_package_name(paths))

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
    options: ReleaseOptions, repo_root: str, paths: RepoPaths, version: str
) -> tuple[str | None, list[str]]:
    """
    Args:
      options: the release to run.
      repo_root: the repository directory.
      paths: the packaging files of the repository.
      version: the version to release.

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
    update_flake_version(paths.flake_nix, version, preview=preview)
    cargo_files = update_cargo_version(repo_root, version, preview=preview)
    _update_packaging_versions(paths, version, preview)

    message = options.message
    if isinstance(changelog_message, str) and changelog_message.strip():
        message = changelog_message.strip()

    _update_packaging_changelogs(paths, version, message, preview)
    return message, cargo_files


def _rehearse(
    options: ReleaseOptions, repo_root: str, paths: RepoPaths, version: str
) -> None:
    """
    Args:
      options: the release to run.
      repo_root: the repository directory.
      paths: the packaging files of the repository.
      version: the version to release.

    Raises:
      Exception: what a file update would raise, before any file is
        written. Only then is the output of the rehearsal shown.
    """
    out = io.StringIO()
    try:
        with redirect_stdout(out):
            _update_files(replace(options, preview=True), repo_root, paths, version)
    except BaseException:
        print(out.getvalue(), end="")
        raise


def _prepare(options: ReleaseOptions, undo: Undo) -> _Prepared:
    repo_root = os.path.dirname(os.path.abspath(options.pyproject_path))
    paths = release_paths(repo_root)
    cargo_inputs = [os.path.join(repo_root, name) for name in CARGO_FILES]
    inputs = release_files(options, paths, cargo_inputs)
    ensure_inputs_tracked(options.expect_tree, inputs)
    ensure_no_edits([*inputs, *deleted_version_files(options.pyproject_path, paths)])
    ensure_writable(inputs)
    ensure_inside(inputs)
    if options.prepare:
        ensure_no_links(inputs)
    ensure_named_tracked(inputs, version_module(options.pyproject_path))
    undo.watch(inputs)
    new_ver = _next_version(options, repo_root)
    version = str(new_ver)
    if not options.preview:
        _rehearse(options, repo_root, paths, version)
        if options.message is None and sys.stdin.isatty():
            undo.typed = ask_changelog_text(options.changelog_path, version)
            options = replace(options, message=undo.typed)
        undo.begin()
    with undo.writing():
        message, cargo_files = _update_files(options, repo_root, paths, version)
    written = release_files(options, paths, cargo_files)
    return _Prepared(
        version=version,
        tag=new_ver.to_tag(with_prefix=True),
        tag_message=message or release_subject(version),
        files=without_ignored(behind_links([*filter(os.path.exists, written)])),
    )


def _commit_and_tag(prepared: _Prepared, undo: Undo, preview: bool) -> None:
    files = pathspecs(prepared.files)
    undo.committing(prepared.tag)
    undo.stage(files, preview)
    message = release_subject(prepared.version)
    run(["commit", "--only", "-m", message, "--", *files], preview=preview)
    if not preview:
        undo.committed()
    sign_unpushed(".", preview=preview)
    commit = "HEAD" if preview else undo.signed()
    tag_annotated(prepared.tag, prepared.tag_message, commit, preview=preview)


def _refuse_closed_main(branch: str, options: ReleaseOptions, asks: bool) -> None:
    """
    Raises:
        RuntimeError: this release would push a branch that takes changes only
            through a pull request, as far as is known here or GitHub is asked.
    """
    way = options.in_two_steps()
    if branch in MAIN_BRANCHES:
        refuse_closed_main(branch, way, ".", push_remote(".", branch) if asks else "")
    refuse_closed_target(branch, options, way, asks)


def _release_impl(options: ReleaseOptions) -> Released:
    branch = released_branch()
    print(f"Releasing on branch: {branch}")

    refuse_unsafe_config(".")
    _refuse_closed_main(branch, options, asks=not options.preview)
    ensure_clean_and_synced(preview=options.preview)
    _refuse_closed_main(branch, options, asks=False)
    ensure_tree("HEAD", options.expect_tree)

    with taken_back(options) as undo:
        prepared = _prepare(options, undo)
        _commit_and_tag(prepared, undo, options.preview)
    released = Released(prepared.tag, branch)
    push_release(released, options, undo)

    if options.preview:
        preview_closing(branch, options)
    else:
        print(f"Release {prepared.version} completed.")
    return released


def _refuse_second_prepare(options: ReleaseOptions) -> None:
    """
    Raises:
        RuntimeError: the newest version of the changelog is not released, so it
            is prepared already, or it was released without a tag.
    """
    repo_root = os.path.dirname(os.path.abspath(options.changelog_path))
    newest = read_changelog_version(repo_root)
    released = [version for _, version in extract_semver_from_tags(released_tags())]
    if not newest or SemVer.parse(newest) in released:
        return
    tag = SemVer.parse(newest).to_tag()
    highest = max(released, default=SemVer.parse(newest))
    if highest > SemVer.parse(newest):
        way = (
            f"{highest.to_tag()} is out already, so it cannot be released any more: "
            "take its entry out, the text can go into the next one, stage that and "
            "repeat."
        )
    else:
        way = (
            "If it is prepared, release it with 'pkgmgr release --finish' after its "
            "merge, or take back what --prepare changed to write it anew."
        )
    raise RuntimeError(
        f"CHANGELOG.md names version {newest}, which is not released yet.\n{way}\n"
        f"If it was released without a tag, set that first: {tagging(tag)}."
    )


def prepare_release(options: ReleaseOptions) -> None:
    """
    Args:
        options: the kind of version, its text, the files and whether this is a
            preview.

    Raises:
        RuntimeError: a prepared version is not released yet.
    """
    refuse_unsafe_config(".")
    if "origin" in list_remotes():
        fetch_origin(prune=False, preview=options.preview)
    _refuse_second_prepare(options)

    with taken_back(options) as undo:
        prepared = _prepare(options, undo)
        undo.stage(pathspecs(prepared.files), options.preview)
    if not options.preview:
        print(
            f"Version {prepared.version} is written and staged. Commit it together "
            "with the change, merge the pull request, then run 'pkgmgr release "
            "--finish' on the main branch."
        )


def release(
    options: ReleaseOptions, publish: Callable[[str], None] | None = None
) -> None:
    """
    Args:
        options: what to release and how; at a terminal a preview runs first,
            unless it is forced.
        publish: publishes the release with the version tag it gets. It runs
            before the branch is closed, because closing moves HEAD away from it.

    Raises:
        ReleaseCancelledError: the user said no after that preview.
        ReleasedBranchKeptError: the release is done, but the branch was not
            closed.
    """
    if options.prepare:
        prepare_release(options)
        return
    released = _tag_and_push(options)
    if publish:
        publish(released.tag)
    if options.close and not options.preview:
        close_released_branch(released, options.force)


def _tag_and_push(options: ReleaseOptions) -> Released:
    if options.retry:
        return retry_release(options)

    run_release = _release_impl
    if options.finish:
        run_release = finish_release
        sync_main(options.preview)
    if options.preview or options.force or not sys.stdin.isatty():
        return run_release(options)

    print("[INFO] Running preview before actual release...\n")
    shown = run_release(replace(options, preview=True))

    if not confirm_proceed_release():
        raise ReleaseCancelledError("Release cancelled, nothing was released.")

    print("\n[INFO] Running REAL release...\n")
    return run_release(replace(options, confirmed=shown.tag))
