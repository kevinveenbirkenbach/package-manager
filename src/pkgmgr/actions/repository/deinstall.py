from __future__ import annotations

import os
import sys

from pkgmgr.actions.worktree.hooks import may_make
from pkgmgr.core.command.ink import repo_links
from pkgmgr.core.command.run import run_command
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.version.installed import NixRunner, remembering_nix


def _names_package(identifier: str, repo_dir: str, run_nix: NixRunner) -> bool:
    """
    Args:
        identifier: a selected repository.
        repo_dir: its directory.
        run_nix: runs the nix command.

    Returns:
        Whether that directory is gone while the Nix profile still holds what
        was installed from it, which is printed.
    """
    if os.path.isdir(repo_dir):
        return False

    from pkgmgr.actions.install.installers.nix.without_checkout import (
        report_without_checkout,
    )

    return report_without_checkout(identifier, repo_dir, run_nix)


def _remove_link(identifier: str, link: str, preview: bool) -> bool:
    if preview:
        print(f"[Preview] Would remove link '{link}'.")
        return True
    try:
        os.remove(link)
    except OSError as exc:
        print(
            f"Error: link '{link}' of {identifier} was not removed: {exc}",
            file=sys.stderr,
        )
        return False
    print(f"Removed link '{link}' for {identifier}.")
    return True


def _make_deinstall(identifier: str, repo_dir: str, preview: bool) -> bool:
    try:
        run_command(["make", "deinstall"], cwd=repo_dir, preview=preview)
    except SystemExit as exc:
        print(
            f"Error: 'make deinstall' of {identifier} failed in '{repo_dir}' with "
            f"exit code {exc.code}. Its output above says why.",
            file=sys.stderr,
        )
        return False
    return True


def _make_step(repo_dir: str, makes: bool | None) -> list[str]:
    if makes is False:
        return []
    step = f"run 'make deinstall' in '{repo_dir}'"
    if makes is None:
        step += (
            " (this target may be missing: the makefile is a link, includes others or "
            "cannot be read)"
        )
    return [step]


def _deinstall(identifier: str, repo_dir: str, links: list[str], preview: bool) -> bool:
    make_step = _make_step(repo_dir, may_make(repo_dir, "deinstall"))
    steps = [*(f"remove the link '{link}'" for link in links), *make_step]
    if not steps:
        print(
            f"Nothing to deinstall for {identifier}: it has no command link of its own "
            "and no 'make deinstall' target."
        )
        return True
    if not confirmed(f"Deinstall {identifier}: {', '.join(steps)}?"):
        print(f"Skipped {identifier}, nothing was changed.")
        return False
    done = [_remove_link(identifier, link, preview) for link in links]
    if make_step:
        done.append(_make_deinstall(identifier, repo_dir, preview))
    return all(done)


def deinstall_repos(
    selected_repos,
    repositories_base_dir,
    bin_dir,
    all_repos,
    preview: bool = False,
) -> None:
    """
    Args:
        selected_repos: the repositories that lose their command links and run
            `make deinstall`, each after one question; no leaves one as it is.
            What the Nix profile holds of one without a checkout is only named.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        bin_dir: the directory that holds the command links.
        all_repos: every configured repository.
        preview: ask as usual, but only print what would be done.

    Raises:
        SystemExit: code 1 after every repository was attempted, when one was
            declined, a link could not be removed or `make deinstall` failed.
    """
    failed = False
    run_nix = remembering_nix()
    for repo in selected_repos:
        identifier = get_repo_identifier(repo, all_repos)
        repo_dir = resolve_repo_dir(repositories_base_dir, repo)
        try:
            links, others = repo_links(repo, repositories_base_dir, bin_dir, all_repos)
        except OSError as exc:
            print(f"Error: {identifier} was not deinstalled: {exc}", file=sys.stderr)
            failed = True
            continue
        for link, target in others.items():
            print(
                f"The link '{link}' to '{target}' stays: nothing shows that pkgmgr made "
                f"it for {identifier}. Remove it by hand if you do not need it."
            )
        if _names_package(identifier, repo_dir, run_nix) and not links:
            continue
        if not _deinstall(identifier, repo_dir, links, preview):
            failed = True
    if failed:
        sys.exit(1)
