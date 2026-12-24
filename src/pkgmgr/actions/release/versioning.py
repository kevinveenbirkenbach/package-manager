"""
Version discovery and bumping helpers for the release workflow.
"""

from __future__ import annotations

import os
import re
from dataclasses import replace

from pkgmgr.core.repository.paths import RepoPaths, resolve_repo_paths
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
from .git_ops import leading_out, listed_files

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
