from __future__ import annotations

import json
import os
from typing import Any

import pkgmgr
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.git import GitRunError
from pkgmgr.core.git.queries import get_tags
from pkgmgr.core.repository.dir import get_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.version.installed import (
    InstalledEnvironment,
    InstalledVersion,
    get_installed_nix_profile_version,
    get_installed_python_version,
)
from pkgmgr.core.version.own import FEATURES, own_version
from pkgmgr.core.version.semver import SemVer, find_latest_version
from pkgmgr.core.version.source import (
    read_ansible_galaxy_version,
    read_debian_changelog_version,
    read_flake_version,
    read_pkgbuild_version,
    read_pyproject_project_name,
    read_pyproject_version,
    read_spec_version,
)

Repository = dict[str, Any]
PYTHON_KEYS = ("pypi", "pip", "python_package", "distribution", "package")
FILE_READERS = (
    ("flake.nix:              ", read_flake_version),
    ("PKGBUILD:               ", read_pkgbuild_version),
    ("debian/changelog:       ", read_debian_changelog_version),
    ("package-manager.spec:   ", read_spec_version),
    ("Ansible Galaxy meta:    ", read_ansible_galaxy_version),
)


def print_own_version(as_json: bool) -> None:
    """
    Args:
        as_json: print ``{"version": ..., "features": [...]}`` instead of the
            bare version.

    Raises:
        SystemExit: the running pkgmgr finds no version of its own.
    """
    try:
        version = own_version(pkgmgr.__file__)
    except LookupError as exc:
        raise SystemExit(str(exc)) from exc
    if as_json:
        print(json.dumps({"version": version, "features": list(FEATURES)}))
    else:
        print(version)


def _python_candidates(repo: Repository, identifier: str) -> list[str]:
    names = [repo.get(key) for key in PYTHON_KEYS]
    found = [name.strip() for name in names if isinstance(name, str) and name.strip()]
    return [*found, identifier]


def _print_installed(
    installed_python: InstalledVersion | None,
    installed_nix: InstalledVersion | None,
) -> None:
    if installed_python:
        print(
            f"Installed (Python env):  {installed_python.version} "
            f"(dist: {installed_python.name})"
        )
    else:
        print("Installed (Python env):  <not installed>")
    if installed_nix:
        print(
            f"Installed (Nix profile): {installed_nix.version} "
            f"(match: {installed_nix.name})"
        )
    else:
        print("Installed (Nix profile): <not installed>")


def _repo_dir(repo: Repository, ctx: CLIContext) -> str | None:
    if repo.get("directory"):
        return repo["directory"]
    try:
        return get_repo_dir(ctx.repositories_base_dir, repo)
    except (AttributeError, KeyError, TypeError):
        return None


def _print_latest_tag(repo_dir: str) -> tuple[str, SemVer] | None:
    try:
        tags = get_tags(cwd=repo_dir)
    except GitRunError as exc:
        print(f"[ERROR] Could not read git tags: {exc}")
        tags = []
    latest = find_latest_version(tags) if tags else None
    if latest:
        print(f"Git (latest SemVer tag): {latest[0]} (parsed: {latest[1]})")
    else:
        print("Git (latest SemVer tag): <none found>")
    return latest


def _print_mismatch(
    latest: tuple[str, SemVer] | None, pyproject_version: str | None
) -> None:
    if not (latest and pyproject_version):
        return
    try:
        file_ver = SemVer.parse(pyproject_version)
    except ValueError:
        print(f"[WARN] pyproject version {pyproject_version!r} is not valid SemVer.")
        return
    if file_ver != latest[1]:
        print(f"[WARN] Version mismatch: Git={latest[1]}, pyproject={file_ver}")


def _report_repository(
    repo: Repository, ctx: CLIContext, environment: InstalledEnvironment
) -> None:
    identifier = get_repo_identifier(repo, ctx.all_repositories)
    python_candidates = _python_candidates(repo, identifier)
    installed_python = get_installed_python_version(
        *python_candidates, environment=environment
    )
    installed_nix = get_installed_nix_profile_version(
        identifier, environment=environment
    )
    repo_dir = _repo_dir(repo, ctx)

    if not repo_dir or not os.path.isdir(repo_dir):
        print(f"\nRepository: {identifier}")
        print("----------------------------------------")
        print(
            "[INFO] Skipped: repository directory does not exist locally, "
            "version detection is not possible."
        )
        _print_installed(installed_python, installed_nix)
        return

    print(f"\nRepository: {repo_dir}")
    print("----------------------------------------")
    latest = _print_latest_tag(repo_dir)
    pyproject_name = read_pyproject_project_name(repo_dir)
    if pyproject_name:
        installed_python = get_installed_python_version(
            pyproject_name, *python_candidates, environment=environment
        )
    _print_installed(installed_python, installed_nix)
    pyproject_version = read_pyproject_version(repo_dir)
    print(f"pyproject.toml:         {pyproject_version or '<not found>'}")
    for label, reader in FILE_READERS:
        print(f"{label}{reader(repo_dir) or '<not found>'}")
    _print_mismatch(latest, pyproject_version)


def handle_version(
    args,
    ctx: CLIContext,
    selected: list[Repository],
) -> None:
    """
    Handle the 'version' command.

    Shows version information from:
      - Git tags
      - packaging metadata
      - installed Python environment
      - installed Nix profile
    """
    if args.json:
        print_own_version(as_json=True)
        return
    if selected:
        print("pkgmgr version info")
        print("====================")
        environment = InstalledEnvironment()
        for repo in selected:
            _report_repository(repo, ctx, environment)
        return
    print_own_version(as_json=False)
