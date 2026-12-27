from __future__ import annotations

import os
import sys
from dataclasses import replace
from functools import partial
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
from pkgmgr.actions.repository.clone import (
    CloneOptions,
    clone_repos,
    foreign_folder,
)
from pkgmgr.actions.repository.guards.signed import (
    NoSignedStateError,
    UnjudgedError,
    UnsignedExit,
    checkout_errors,
)
from pkgmgr.core.git.errors import told
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.signed_state import followed_keys
from pkgmgr.core.version.installed import remembering_nix

Repository = dict[str, Any]

UNSIGNED = "no signed version was found"

INSTALLERS = [
    MakefileInstaller(),
    ArchPkgbuildInstaller(),
    DebianControlInstaller(),
    RpmSpecInstaller(),
    NixFlakeInstaller(),
    PythonInstaller(),
]
"""Preference order: the pipeline runs the first supported hook and stops."""


def _clone_missing(ctx: RepoContext, repo_dir: str, silent: bool) -> bool:
    """
    Returns:
        Whether the repository is there now, and is what its entry pins or was
        taken with a yes.

    Raises:
        UnsignedExit: it is not there for want of a signed version.
    """
    print(f"Repository directory '{repo_dir}' does not exist. Cloning it now...")
    options = CloneOptions(
        ctx.clone_mode, ctx.preview, ctx.no_verification, silent=silent
    )
    unsigned = None
    try:
        clone_repos([ctx.repo], ctx.repositories_base_dir, ctx.all_repos, options)
    except UnsignedExit as exc:
        unsigned = exc
    if os.path.exists(repo_dir):
        return True
    print(f"Cloning failed for repository {ctx.identifier}. Skipping installation.")
    report_without_checkout(ctx.identifier, repo_dir, remembering_nix())
    if unsigned:
        raise unsigned
    return False


def _verify_repo(ctx: RepoContext, repo_dir: str, silent: bool) -> bool:
    """
    Args:
        ctx: the repository.
        repo_dir: its checkout.
        silent: ask nobody, so only --no-verification installs what does not fit.

    Returns:
        Whether the installation may go on: the checkout is what the config pins,
        nothing is pinned, --no-verification is set, or the user says yes.

    Raises:
        NoSignedStateError: the config pins keys, and no state is signed by them,
            or nobody can tell.
    """
    unasked = ctx.no_verification and (ctx.preview or not followed_keys(ctx.repo))
    if unasked or not ctx.repo.get("verified"):
        return True
    errors = checkout_errors(ctx.repo, repo_dir, local=ctx.preview)
    if ctx.no_verification or not errors:
        return True

    print(f"Warning: Verification failed for {ctx.identifier}:")
    for err in errors:
        print(f"  - {err}")
    if not silent and confirmed("Continue anyway?"):
        return True
    print(f"Skipping installation for {ctx.identifier}.")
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
    clone_mode: str | None,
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


def _install(pipeline: InstallationPipeline, ctx: RepoContext, silent: bool) -> str:
    """
    Args:
        pipeline: runs the installers.
        ctx: the repository; its repo_dir is found here.
        silent: ask nothing.

    Returns:
        Why the repository was not installed, "" when it was.
    """
    repo_dir = resolve_repo_dir(ctx.repositories_base_dir, ctx.repo)
    foreign = foreign_folder(repo_dir)
    if foreign:
        print(
            f"[ERROR] {ctx.identifier} needs a folder of your own: {foreign}",
            file=sys.stderr,
        )
        return "its folder belongs to another user"
    if not os.path.exists(repo_dir):
        if not _clone_missing(ctx, repo_dir, silent):
            return "clone/ensure repo directory failed"
    elif not _verify_repo(ctx, repo_dir, silent):
        return "verification failed"
    pipeline.run(replace(ctx, repo_dir=repo_dir))
    return ""


def _attempt(pipeline: InstallationPipeline, ctx: RepoContext, silent: bool) -> str:
    """
    Args:
        pipeline: as _install takes it.
        ctx: as _install takes it.
        silent: as _install takes it.

    Returns:
        As _install, also for a repository that ends with an error, so that the
        next one still gets its turn.
    """
    try:
        return _install(pipeline, ctx, silent)
    except UnsignedExit:
        return UNSIGNED
    except NoSignedStateError as exc:
        print(f"Warning: Verification failed for {ctx.identifier}:\n  - {exc}")
        if not isinstance(exc, UnjudgedError):
            print(
                "When the owner has signed a version since your last pull, `pkgmgr "
                f"pull {ctx.identifier}` brings it."
            )
        print(f"Skipping installation for {ctx.identifier}.")
        return UNSIGNED
    except SystemExit as exc:
        failed = f"failed (exit={exc.code})"
        reason = f"installer {failed}"
    except Exception as exc:  # noqa: BLE001
        failed = f"hit an unexpected error: {told(exc)}"
        reason = f"unexpected error: {told(exc)}"
    if not ctx.quiet:
        print(f"[Warning] install: repository {ctx.identifier} {failed}. Continuing...")
    return reason


def _stop_after(failures: list[tuple[str, str]], silent: bool) -> None:
    """
    Args:
        failures: each repository that failed, with the reason.
        silent: as install_repos takes it.

    Raises:
        UnsignedExit: as install_repos.
        SystemExit: as install_repos.
    """
    if UNSIGNED in [reason for _identifier, reason in failures]:
        raise UnsignedExit
    if failures and not silent:
        raise SystemExit(1)


def install_repos(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    bin_dir: str,
    all_repos: list[Repository],
    no_verification: bool,
    preview: bool,
    quiet: bool,
    clone_mode: str | None,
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
        clone_mode: how a missing repository is cloned; None for the
            `clone_mode` of its entry, else ssh.
        update_dependencies: reaches the installers, and none of them reads it.
        force_update: run the installers of the active layer again, even when
            that layer is loaded already.
        silent: a repository that fails gives a warning, and the exit code of
            the command stays 0, unless one has no signed state.
        emit_summary: name all that failed at the end.

    Raises:
        UnsignedExit: a repository has no signed state.
        SystemExit: with code 1 when another one failed and silent is not set.
    """
    pipeline = InstallationPipeline(INSTALLERS)
    failures: list[tuple[str, str]] = []
    context = partial(
        _create_context,
        repo_dir="",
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

    for repo in selected_repos:
        identifier = get_repo_identifier(repo, all_repos)
        ctx = context(repo=repo, identifier=identifier)
        reason = _attempt(pipeline, ctx, silent)
        if reason:
            failures.append((identifier, reason))

    if failures and emit_summary and not quiet:
        print("\n[pkgmgr] Installation finished with warnings:")
        for ident, msg in failures:
            print(f"  - {ident}: {msg}")

    _stop_after(failures, silent)
