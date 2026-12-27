"""
Version discovery and bumping helpers for the release workflow.
"""

from __future__ import annotations

import os
import re
import tempfile
from dataclasses import replace
from pathlib import Path

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import get_repo_root
from pkgmgr.core.repository.paths import RepoPaths, resolve_repo_paths
from pkgmgr.core.text import visible
from pkgmgr.core.version.flake import read_flake_version
from pkgmgr.core.version.semver import (
    SemVer,
    bump_major,
    bump_minor,
    bump_patch,
    find_latest_version,
)
from pkgmgr.core.version.source import (
    read_cargo_version,
    read_changelog_version,
    read_debian_changelog_version,
    read_pkgbuild_version,
    read_pyproject_version,
    read_spec_version,
)

from .files import version_module
from .git_ops import listed_files, pathspecs
from .options import ReleaseOptions

FILE_SOURCES = {
    "pyproject.toml": read_pyproject_version,
    "CHANGELOG.md": read_changelog_version,
    "flake.nix": read_flake_version,
    "PKGBUILD": read_pkgbuild_version,
    "RPM spec": read_spec_version,
    "debian/changelog": read_debian_changelog_version,
    "Cargo.toml": read_cargo_version,
}
WITH_REVISION = ("PKGBUILD", "RPM spec", "debian/changelog")
_CORE_VERSION = re.compile(r"^v?(\d+\.\d+\.\d+)")
_SEARCHED = {
    "arch_pkgbuild": re.compile(r"(packaging/arch/)?PKGBUILD"),
    "debian_changelog": re.compile(r"(packaging/)?debian/changelog"),
    "debian_control": re.compile(r"(packaging/)?debian/control"),
    "rpm_spec": re.compile(r"(packaging/fedora/)?[^/]*\.spec"),
}


PACKAGING = re.compile(
    r"pyproject\.toml|Cargo\.toml|flake\.nix|(packaging/arch/)?PKGBUILD"
    r"|(packaging/)?debian/(changelog|control)|(packaging/fedora/)?[^/]+\.spec"
)


def declared_versions(repo_dir: str) -> dict[str, str]:
    """
    Args:
        repo_dir: a repository root, or a folder with some of its version files.

    Returns:
        The version that each of these files names, by the name of the file: with
        a suffix like -rc.1, but without the revision of a distribution package.
    """
    versions: dict[str, str] = {}
    for source, read in FILE_SOURCES.items():
        found = read(repo_dir) or ""
        if _CORE_VERSION.match(found):
            version = found.split()[0].removeprefix("v")
            if source in WITH_REVISION and "-" in version:
                version = version.rpartition("-")[0]
            versions[source] = version
    return versions


def ensure_writable(files: list[str]) -> None:
    """
    Args:
      files: files the release reads and writes, also missing ones.

    Raises:
      RuntimeError: one of them is closed for this user; found out only when its
        turn comes, it would leave the files before it changed.
    """
    closed = [
        name
        for name in files
        if os.path.exists(name) and not os.access(name, os.R_OK | os.W_OK)
    ]
    if closed:
        raise RuntimeError(
            "The version is written into these files, and this user may not read and "
            "write them:\n" + "\n".join(map(visible, closed))
        )


def ensure_no_links(files: list[str]) -> None:
    """
    Args:
      files: files a prepared release writes and stages, also missing ones.

    Raises:
      RuntimeError: one of them is a symbolic link or lies behind one; git would
        not stage the version in the file it leads to.
    """
    links = [name for name in files if os.path.realpath(name) != os.path.abspath(name)]
    if links:
        raise RuntimeError(
            "A pull request can bring the version only in files, and symbolic links "
            f"lead to these: {', '.join(map(visible, links))}. Put the files "
            "themselves there, then repeat."
        )


def leading_out(files: list[str]) -> list[str]:
    """
    Returns:
      Those of the files that a symbolic link leads out of the repository.
    """
    if all(os.path.realpath(name) == os.path.abspath(name) for name in files):
        return []
    root = os.path.realpath(get_repo_root() or os.getcwd())
    return [
        name
        for name in files
        if os.path.commonpath([root, os.path.realpath(name)]) != root
    ]


def ensure_inside(files: list[str]) -> None:
    """
    Raises:
      RuntimeError: a symbolic link leads a file the release writes out of the
        repository.
    """
    outside = leading_out(files)
    if outside:
        raise RuntimeError(
            "A symbolic link leads out of the repository, so the release would "
            f"change a file there: {', '.join(map(visible, outside))}. Put the file "
            "itself in its place."
        )


def ensure_named_tracked(files: list[str], module: str | None) -> None:
    """
    Args:
      files: files the release writes, also missing ones.
      module: the one of them that pyproject.toml names for the version.

    Raises:
      RuntimeError: git does not track the file behind a symbolic link, or the
        module, so the release would write into a file that is not part of the
        repository.
    """
    named = {
        name: os.path.relpath(os.path.realpath(name))
        for name in files
        if os.path.lexists(name)
        and (name == module or os.path.realpath(name) != os.path.abspath(name))
    }
    if not named:
        return
    tracked = listed_files("ls-files", "--", *pathspecs([*named.values()]))
    unknown = [visible(name) for name, file in named.items() if file not in tracked]
    if unknown:
        raise RuntimeError(
            "The version goes only into files that git tracks, and it does not track "
            f"what a symbolic link or pyproject.toml names here: {', '.join(unknown)}. "
            "Add that file to the repository, or put another one in its place."
        )


def behind_links(files: list[str]) -> list[str]:
    """
    Args:
      files: files the release has written.

    Returns:
      Each once, as the file that git tracks: behind a symbolic link the one it
      leads to.
    """
    found = dict.fromkeys(os.path.realpath(name) for name in files)
    return [os.path.relpath(name) for name in found]


def without_ignored(files: list[str]) -> list[str]:
    """
    Args:
      files: files the release has written.

    Returns:
      Those that git may stage; the Cargo.lock of a library is often ignored.
    """
    listing = ["ls-files", "--others", "--ignored", "--exclude-standard", "--", *files]
    ignored = run(listing).splitlines() if files else []
    return [name for name in files if os.path.relpath(name) not in ignored]


def release_paths(repo_root: str) -> RepoPaths:
    """
    Args:
        repo_root: the root of the repository.

    Returns:
        Its packaging files, without a flake.nix that a link leads out of the
        repository and that names no version, because no release writes that one.
    """
    paths = resolve_repo_paths(repo_root)
    if leading_out([paths.flake_nix]) and not read_flake_version(repo_root):
        return replace(paths, flake_nix="")
    return paths


def _search_order(name: str) -> tuple[bool, bool, str]:
    """
    Args:
        name: a packaging file, relative to the root of the repository.

    Returns:
        A key that sorts files of one kind as resolve_repo_paths() prefers them.
    """
    preferred = name == "packaging/fedora/package-manager.spec"
    return not name.startswith("packaging/"), not preferred, name


def deleted_version_files(pyproject_path: str, paths: RepoPaths) -> list[str]:
    """
    Args:
        pyproject_path: the pyproject.toml of the repository in the current
            directory.
        paths: the packaging files that were found in it.

    Returns:
        The files a release would write if they had not been deleted, also when
        it would take another one now, and the debian/control that names the
        package in debian/changelog. A staged deletion counts as wanted.
    """
    deleted = listed_files("ls-files", "--deleted")
    module = version_module(pyproject_path, deleted)
    chosen = {os.path.relpath(module)} if module else set()
    for kind, form in _SEARCHED.items():
        names = [*filter(form.fullmatch, deleted)]
        found = getattr(paths, kind)
        if found:
            names.append(os.path.relpath(found))
        if names and (kind != "debian_control" or paths.debian_changelog):
            chosen.add(min(names, key=_search_order))
    return [name for name in deleted if name in chosen]


def text_at(commit: str, path: str) -> str:
    """
    Args:
        commit: a commit of the main branch.
        path: a file of the checkout.

    Returns:
        The text of that file in the commit, empty when it is not there.

    Raises:
        RuntimeError: the text cannot be read.
    """
    try:
        return run(["show", f"{commit}:./{os.path.relpath(path)}"])
    except GitRunError:
        return ""
    except UnicodeDecodeError as exc:
        raise RuntimeError(f"{path} cannot be read: {exc}.") from exc


def packaged_versions(commit: str) -> dict[str, str]:
    """
    Args:
        commit: a commit of the main branch.

    Returns:
        The version that each packaging file of that commit gives the project,
        without the number of the package that some add. One that is no UTF-8
        text is left out, as when a release writes them, and so is a spec file
        whose name is no UTF-8. pyproject.toml, which holds the name of the
        project, is not among them.
    """
    files = listed_files("ls-tree", "-r", "--name-only", commit)
    with tempfile.TemporaryDirectory() as folder:
        copy = os.path.join(folder, os.path.basename(os.getcwd()))
        for path in filter(PACKAGING.fullmatch, files):
            try:
                text = text_at(commit, path)
            except RuntimeError:
                continue
            if text:
                target = Path(copy, path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
        named = declared_versions(copy)
        named.pop("pyproject.toml", None)
        return named


def release_files(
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


def file_versions(repo_dir: str) -> dict[str, SemVer]:
    """
    Args:
        repo_dir: a repository root.

    Returns:
        The version that each of its version files names, without any suffix.
    """
    return {
        source: SemVer.parse(_CORE_VERSION.findall(version)[0])
        for source, version in declared_versions(repo_dir).items()
    }


def determine_current_version(repo_dir: str, tags: list[str]) -> SemVer:
    """
    Determine the highest version across the latest SemVer tag and every
    version file the release writes.

    Args:
        repo_dir: repository root holding the version files.
        tags: the tags to count, those of the checkout or of the server.

    Returns:
        The highest version found, or 0.0.0 when no source has one.
    """
    versions = file_versions(repo_dir)
    latest = find_latest_version(tags)
    if latest is not None:
        versions["tag"] = latest[1]
    if not versions:
        return SemVer(0, 0, 0)

    highest = max(versions.values())
    if len(set(versions.values())) > 1:
        found = ", ".join(f"{source} {ver}" for source, ver in versions.items())
        print(f"[INFO] Version sources disagree ({found}); starting from {highest}.")
    return highest


def bump_semver(current: SemVer, release_type: str) -> SemVer:
    """
    Bump the given SemVer according to the release type.

    release_type must be one of: "major", "minor", "patch".
    """
    if release_type == "major":
        return bump_major(current)
    if release_type == "minor":
        return bump_minor(current)
    if release_type == "patch":
        return bump_patch(current)

    raise ValueError(f"Unknown release type: {release_type!r}")
