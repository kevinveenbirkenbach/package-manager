from __future__ import annotations

import os
from typing import Any

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.makefile import (
    MakefileInstaller,
)
from pkgmgr.actions.install.installers.nix import (
    NixFlakeInstaller,
)
from pkgmgr.actions.install.installers.nix.without_checkout import (
    report_without_checkout,
)
from pkgmgr.actions.install.installers.os_packages import (
    ArchPkgbuildInstaller,
    DebianControlInstaller,
    RpmSpecInstaller,
)
from pkgmgr.actions.install.installers.python import PythonInstaller
from pkgmgr.actions.install.pipeline import InstallationPipeline
from pkgmgr.actions.repository.clone import CloneOptions, clone_repos
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.verify import verify_repository
from pkgmgr.core.version.installed import remembering_nix

Repository = dict[str, Any]

INSTALLERS = [
    MakefileInstaller(),
    ArchPkgbuildInstaller(),
    DebianControlInstaller(),
    RpmSpecInstaller(),
    NixFlakeInstaller(),
    PythonInstaller(),
]
"""Preference order: the pipeline runs the first supported hook and stops."""


def _ensure_repo_dir(
    repo: Repository,
    repositories_base_dir: str,
    all_repos: list[Repository],
    preview: bool,
    clone_mode: str,
    identifier: str,
    silent: bool,
) -> str | None:
    """
    Returns:
        The absolute path of the repository, which nobody has verified yet, or
        None when cloning failed.
    """
    repo_dir = resolve_repo_dir(repositories_base_dir, repo)

    if not os.path.exists(repo_dir):
        print(f"Repository directory '{repo_dir}' does not exist. Cloning it now...")
        options = CloneOptions(
            mode=clone_mode, preview=preview, no_verification=True, silent=silent
        )
        clone_repos([repo], repositories_base_dir, all_repos, options)
        if not os.path.exists(repo_dir):
            print(f"Cloning failed for repository {identifier}. Skipping installation.")
            report_without_checkout(identifier, repo_dir, remembering_nix())
            return None

    return repo_dir


def _verify_repo(
    repo: Repository,
    repo_dir: str,
    no_verification: bool,
    identifier: str,
    silent: bool,
) -> bool:
    """
    Returns:
        Whether the installation may go on: the checkout is what the config pins,
        nothing is pinned, --no-verification is set, or the user says yes. A
        silent run asks nobody, so only --no-verification installs the rest.
    """
    if no_verification or not repo.get("verified"):
        return True
    verified_ok, errors, _commit_hash, _signing_key = verify_repository(repo, repo_dir)
    if verified_ok:
        return True

    print(f"Warning: Verification failed for {identifier}:")
    for err in errors:
        print(f"  - {err}")
    if not silent and confirmed("Continue anyway?"):
        return True
    print(f"Skipping installation for {identifier}.")
    return False


def _create_context(
    repo: Repository,
    identifier: str,
    repo_dir: str,
    repositories_base_dir: str,
    bin_dir: str,
    all_repos: list[Repository],
    no_verification: bool,
    preview: bool,
    quiet: bool,
    clone_mode: str,
    update_dependencies: bool,
    force_update: bool,
) -> RepoContext:
    return RepoContext(
        repo=repo,
        identifier=identifier,
        repo_dir=repo_dir,
        repositories_base_dir=repositories_base_dir,
        bin_dir=bin_dir,
        all_repos=all_repos,
        no_verification=no_verification,
        preview=preview,
        quiet=quiet,
        clone_mode=clone_mode,
        update_dependencies=update_dependencies,
        force_update=force_update,
    )


def install_repos(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    bin_dir: str,
    all_repos: list[Repository],
    no_verification: bool,
    preview: bool,
    quiet: bool,
    clone_mode: str,
    update_dependencies: bool,
    force_update: bool = False,
    silent: bool = False,
    emit_summary: bool = True,
) -> None:
    """
    Args:
        selected_repos: the repositories to install.
        repositories_base_dir: the directory of all checkouts.
        bin_dir: the directory of the command links.
        all_repos: every configured repository, for the names they get.
        no_verification: take a repository whose pin does not fit.
        preview: print the commands instead of running them.
        quiet: print less.
        clone_mode: how a missing repository is cloned.
        update_dependencies: reaches the installers, and none of them reads it.
        force_update: run the installers of the active layer again, even when
            that layer is loaded already.
        silent: a repository that fails gives a warning, and the exit code of
            the command stays 0.
        emit_summary: name all that failed at the end.
    """
    pipeline = InstallationPipeline(INSTALLERS)
    failures: list[tuple[str, str]] = []

    for repo in selected_repos:
        identifier = get_repo_identifier(repo, all_repos)

        try:
            repo_dir = _ensure_repo_dir(
                repo=repo,
                repositories_base_dir=repositories_base_dir,
                all_repos=all_repos,
                preview=preview,
                clone_mode=clone_mode,
                identifier=identifier,
                silent=silent,
            )
            if not repo_dir:
                failures.append((identifier, "clone/ensure repo directory failed"))
                continue

            if not _verify_repo(repo, repo_dir, no_verification, identifier, silent):
                failures.append((identifier, "verification failed"))
                continue

            ctx = _create_context(
                repo=repo,
                identifier=identifier,
                repo_dir=repo_dir,
                repositories_base_dir=repositories_base_dir,
                bin_dir=bin_dir,
                all_repos=all_repos,
                no_verification=no_verification,
                preview=preview,
                quiet=quiet,
                clone_mode=clone_mode,
                update_dependencies=update_dependencies,
                force_update=force_update,
            )

            pipeline.run(ctx)

        except SystemExit as exc:
            code = exc.code if isinstance(exc.code, int) else str(exc.code)
            failures.append((identifier, f"installer failed (exit={code})"))
            if not quiet:
                print(
                    f"[Warning] install: repository {identifier} failed (exit={code}). Continuing..."
                )
            continue
        except Exception as exc:  # noqa: BLE001 - batch boundary: one repository must never abort the run
            failures.append((identifier, f"unexpected error: {exc}"))
            if not quiet:
                print(
                    f"[Warning] install: repository {identifier} hit an unexpected error: {exc}. Continuing..."
                )
            continue

    if failures and emit_summary and not quiet:
        print("\n[pkgmgr] Installation finished with warnings:")
        for ident, msg in failures:
            print(f"  - {ident}: {msg}")

    if failures and not silent:
        raise SystemExit(1)
