from __future__ import annotations

import io
import os
import shlex
import sys
from collections.abc import Callable
from contextlib import redirect_stdout
from dataclasses import dataclass, replace

from pkgmgr.actions.branch import close_branch
from pkgmgr.actions.repository._trusted import push_remote
from pkgmgr.actions.repository.guards.closed_main import refuse_closed_main
from pkgmgr.actions.repository.push import (
    push_branch,
    refuse_unsafe_config,
    sign_unpushed,
)
from pkgmgr.core.git import GitRunError
from pkgmgr.core.git.commands import add, commit, fetch, tag_annotated
from pkgmgr.core.git.queries import (
    get_current_branch,
    get_tags,
    list_remotes,
    resolve_base_branch,
)
from pkgmgr.core.repository.package_name import resolve_package_name
from pkgmgr.core.repository.paths import RepoPaths, resolve_repo_paths
from pkgmgr.core.text import visible
from pkgmgr.core.version.semver import SemVer, extract_semver_from_tags
from pkgmgr.core.version.source import read_changelog_version

from .files import (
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
    ensure_clean_and_synced,
    ensure_inputs_tracked,
    ensure_no_edits,
    ensure_no_links,
    ensure_tree,
    ensure_writable,
    move_latest,
    server_refs,
    without_ignored,
)
from .options import ReleaseOptions
from .prompts import closing_question, confirm_proceed_release, may_close_branch
from .retry import retry_release
from .versioning import (
    bump_semver,
    deleted_version_files,
    determine_current_version,
)

CARGO_FILES = ("Cargo.toml", "Cargo.lock")


class ReleaseCancelledError(RuntimeError):
    pass


class ReleasedBranchKeptError(RuntimeError):
    pass


@dataclass(frozen=True)
class _Prepared:
    version: str
    tag: str
    tag_message: str
    files: list[str]


def _current_branch() -> str:
    try:
        return get_current_branch() or "main"
    except GitRunError:
        return "main"


def _release_files(
    options: ReleaseOptions, paths: RepoPaths, extra: list[str]
) -> list[str]:
    """
    Args:
      options: the release to run.
      paths: the packaging files of the repository.
      extra: further files the release writes.

    Returns:
      Every file a release writes when the repository has it. One can be missing:
      deleted, never there, or a link that leads nowhere.
    """
    files = (
        options.pyproject_path,
        version_module(options.pyproject_path),
        options.changelog_path,
        paths.flake_nix,
        paths.arch_pkgbuild,
        paths.rpm_spec,
        paths.debian_changelog,
        *extra,
    )
    return [name for name in files if name]


def _next_version(options: ReleaseOptions, repo_root: str):
    tags = _released_tags() if options.prepare else get_tags()
    current_ver = determine_current_version(repo_root, tags)
    new_ver = bump_semver(current_ver, options.release_type)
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
    # Exception: the changelog refuses a message its lint rejects; it goes first,
    # so that a refused release leaves no version behind.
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


def _prepare(options: ReleaseOptions) -> _Prepared:
    repo_root = os.path.dirname(os.path.abspath(options.pyproject_path))
    paths = resolve_repo_paths(repo_root)
    cargo_inputs = [os.path.join(repo_root, name) for name in CARGO_FILES]
    inputs = _release_files(options, paths, cargo_inputs)
    ensure_inputs_tracked(options.expect_tree, inputs)
    ensure_no_edits([*inputs, *deleted_version_files(options.pyproject_path, paths)])
    ensure_writable(inputs)
    if options.prepare:
        ensure_no_links(inputs)
    new_ver = _next_version(options, repo_root)
    version = str(new_ver)
    if not options.preview:
        _rehearse(options, repo_root, paths, version)
    message, cargo_files = _update_files(options, repo_root, paths, version)
    written = _release_files(options, paths, cargo_files)
    return _Prepared(
        version=version,
        tag=new_ver.to_tag(with_prefix=True),
        tag_message=message or f"Release version {version}",
        files=without_ignored([p for p in written if os.path.exists(p)]),
    )


def _is_online(tag: str) -> bool:
    """
    Returns:
        Whether origin has the tag, also when it does not answer.
    """
    try:
        return bool(server_refs(f"refs/tags/{tag}"))
    except GitRunError:
        return True


def _left_here(tag: str, branch: str) -> str:
    """
    Returns:
        What a refused push leaves in the checkout, and how to go on.
    """
    left = (
        f"The release commit and {tag} are still here, 'pkgmgr release --retry' "
        "sends them again."
    )
    elsewhere = branch not in MAIN_BRANCHES or push_remote(".", branch) != "origin"
    if elsewhere or _is_online(tag):
        return left
    return (
        f"{left}\nIf {branch} takes changes only through a pull request, bring the "
        "commit there on a branch of its own:\n"
        f"  git push origin HEAD:refs/heads/chore/release-{tag} &&\n"
        f"  git tag -d {tag} &&\n"
        f"  git reset --keep origin/{branch}\n"
        "After its merge run 'pkgmgr release --finish'."
    )


def _commit_tag_push(prepared: _Prepared, branch: str, preview: bool) -> None:
    """
    Raises:
        RuntimeError: a server refused the push.
    """
    add(prepared.files, preview=preview)
    commit(f"Release version {prepared.version}", all=True, preview=preview)
    sign_unpushed(".", preview=preview)
    tag_annotated(prepared.tag, prepared.tag_message, "HEAD", preview=preview)
    try:
        push_branch(".", [], sign=True, refs=(prepared.tag,), preview=preview)
    except RuntimeError as exc:
        if preview:
            raise
        raise RuntimeError(f"{exc}\n{_left_here(prepared.tag, branch)}") from exc


def _preview_closing(branch: str, options: ReleaseOptions) -> None:
    if options.close and branch not in MAIN_BRANCHES:
        action = "answer with yes" if options.force else "ask"
        print(f"[PREVIEW] Would {action} at the end: {closing_question(branch)}")


def _close_released_branch(force: bool) -> None:
    """
    Raises:
        ReleasedBranchKeptError: the user said no, nobody could answer, or
            closing failed.
    """
    branch = _current_branch()
    if branch in MAIN_BRANCHES:
        print(f"[INFO] The current branch is {branch}, which is never closed.")
        return

    if not may_close_branch(branch, force):
        raise ReleasedBranchKeptError(
            f"The release is done, but branch {branch!r} stays, because nobody "
            "confirmed closing it. To close it, run "
            f"'pkgmgr branch close {shlex.quote(branch)}'."
        )

    print(f"[INFO] Closing branch {branch} after successful release...")
    try:
        close_branch(name=branch, base_branch="main", cwd=".", force=True)
    except RuntimeError as exc:
        raise ReleasedBranchKeptError(
            f"The release is done, but closing branch {branch!r} failed: {exc}"
        ) from exc


def _refuse_closed_main(branch: str, options: ReleaseOptions) -> None:
    """
    Raises:
        RuntimeError: this release would push the main branch, which takes
            changes only through a pull request.
    """
    if branch not in MAIN_BRANCHES:
        if not options.close:
            return
        branch = resolve_base_branch(*MAIN_BRANCHES)
    refuse_closed_main(
        branch,
        f"Run 'pkgmgr release {options.release_type} --prepare' on the branch of the "
        "pull request and 'pkgmgr release --finish' after its merge.",
        ".",
    )


def _release_impl(options: ReleaseOptions) -> None:
    branch = _current_branch()
    print(f"Releasing on branch: {branch}")

    refuse_unsafe_config(".")
    _refuse_closed_main(branch, options)
    ensure_clean_and_synced(preview=options.preview)
    # Exception: the pull can bring the rule that closes main, so ask once more.
    _refuse_closed_main(branch, options)
    ensure_tree("HEAD", options.expect_tree)

    prepared = _prepare(options)
    _commit_tag_push(prepared, branch, options.preview)
    move_latest(prepared.tag, by_server=False, preview=options.preview)

    if options.preview:
        _preview_closing(branch, options)
        return

    print(f"Release {prepared.version} completed.")


def _released_tags() -> list[str]:
    """
    Returns:
        The tags of the server; those of the checkout when it has no origin.
    """
    if "origin" not in list_remotes():
        return get_tags()
    return [ref.removeprefix("refs/tags/") for ref in server_refs("refs/tags/*")]


def _refuse_second_prepare(options: ReleaseOptions) -> None:
    """
    Raises:
        RuntimeError: the newest version of the changelog is not released, so it
            is prepared already, or it was released without a tag.
    """
    repo_root = os.path.dirname(os.path.abspath(options.changelog_path))
    newest = read_changelog_version(repo_root)
    released = [version for _, version in extract_semver_from_tags(_released_tags())]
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
        "If it was released without a tag, set that first: "
        f"'git tag -a {tag} <commit>' and 'git push origin {tag}'."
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
        fetch("origin", tags=True, force=True, preview=options.preview)
    _refuse_second_prepare(options)

    prepared = _prepare(options)
    add(prepared.files, preview=options.preview)
    if not options.preview:
        print(
            f"Version {prepared.version} is written and staged. Commit it together "
            "with the change, merge the pull request, then run 'pkgmgr release "
            "--finish' on the main branch."
        )


def release(options: ReleaseOptions, publish: Callable[[], None] | None = None) -> None:
    """
    Args:
        options: what to release and how; at a terminal a preview runs first,
            unless it is forced.
        publish: publishes the release. It runs before the branch is closed,
            because closing moves HEAD away from the version tag.

    Raises:
        ReleaseCancelledError: the user said no after that preview.
        ReleasedBranchKeptError: the release is done, but the branch was not
            closed.
    """
    if options.prepare:
        prepare_release(options)
        return
    _tag_and_push(options)
    if publish:
        publish()
    if options.close and not options.preview and not options.retry:
        _close_released_branch(options.force)


def _tag_and_push(options: ReleaseOptions) -> None:
    if options.retry:
        ensure_tree("HEAD", options.expect_tree)
        retry_release(pyproject_path=options.pyproject_path, preview=options.preview)
        return

    run_release = _release_impl
    if options.finish:
        run_release = finish_release
        sync_main(options.preview)
    if options.preview or options.force or not sys.stdin.isatty():
        run_release(options)
        return

    print("[INFO] Running preview before actual release...\n")
    run_release(replace(options, preview=True))

    if not confirm_proceed_release():
        raise ReleaseCancelledError("Release cancelled, nothing was released.")

    print("\n[INFO] Running REAL release...\n")
    run_release(options)
