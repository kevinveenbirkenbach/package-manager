from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from pkgmgr.actions.mirror.git_remote import build_default_ssh_url
from pkgmgr.actions.repository.guards.signed import check_out_signed
from pkgmgr.core.git.commands import GitCloneError
from pkgmgr.core.git.commands import clone as git_clone
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.signed_state import followed_keys
from pkgmgr.core.repository.verify import verify_repository

Repository = dict[str, Any]

MODES = {"ssh": "SSH", "https": "HTTPS", "shallow": "HTTPS (shallow)"}
USUAL_MODE = "ssh"


@dataclass(frozen=True)
class CloneOptions:
    """
    Attributes:
        mode: "ssh", with a question before HTTPS replaces it, "https" or
            "shallow"; None for the `clone_mode` of each entry, else "ssh".
        preview: print the clones instead of running them.
        no_verification: take each clone without a look at its `verified` pins.
        extra_args: more arguments for `git clone`.
        silent: do not ask whether HTTPS may replace a failed SSH clone; it may
            not.
    """

    mode: str | None
    preview: bool
    no_verification: bool
    extra_args: Sequence[str] = ()
    silent: bool = False


def _build_clone_url(repo: Repository, clone_mode: str | None) -> str | None:
    if clone_mode == "ssh":
        return build_default_ssh_url(repo)
    if repo.get("replacement"):
        return f"https://{repo['replacement']}.git"
    parts = [str(repo.get(key) or "") for key in ("provider", "account", "repository")]
    return f"https://{'/'.join(parts)}.git" if all(parts) else None


def _clone(
    repo: Repository, identifier: str, repo_dir: str, options: CloneOptions
) -> bool:
    """
    Args:
        repo: the repository's config entry.
        identifier: its name for the output.
        repo_dir: where the checkout goes.
        options: how to clone it.

    Returns:
        Whether git cloned it; a failure is printed.
    """
    label = MODES.get(options.mode or "")
    if not label:
        print(
            f"[ERROR] The clone_mode of '{identifier}' in the config must be one of "
            f"{', '.join(MODES)}.",
            file=sys.stderr,
        )
        return False
    url = _build_clone_url(repo, options.mode)
    if not url:
        print(
            f"[ERROR] The config of '{identifier}' names no provider, account and "
            "repository, so there is no URL to clone from.",
            file=sys.stderr,
        )
        return False
    print(
        f"[INFO] Attempting to clone '{identifier}' using {label} "
        f"from {url} into '{repo_dir}'."
    )
    depth = ["--depth", "1", "--single-branch"] if options.mode == "shallow" else []
    judged = not options.no_verification and followed_keys(repo)
    later = ["--no-checkout"] if judged else []
    arguments = [*depth, *options.extra_args, *later, url, repo_dir]
    parent_dir = os.path.dirname(repo_dir)
    if not options.preview:
        os.makedirs(parent_dir, exist_ok=True)
    try:
        git_clone(arguments, cwd=parent_dir, preview=options.preview)
    except GitCloneError as exc:
        print(f"[WARNING] {label} clone failed for '{identifier}': {exc}")
        return False
    return True


def _accepted(repo: Repository, identifier: str, repo_dir: str) -> bool:
    """
    Returns:
        Whether the fresh clone is what the config pins, or the user takes it
        anyway. One that pins keys gets its newest signed state here.
    """
    if followed_keys(repo):
        return check_out_signed(repo, identifier, repo_dir)
    verified_ok, errors, _commit_hash, _signing_key = verify_repository(repo, repo_dir)
    if verified_ok:
        return True
    print(f"Warning: Verification failed for {identifier} after cloning:")
    for err in errors:
        print(f"  - {err}")
    if confirmed("Proceed anyway?"):
        return True
    print(
        f"[ERROR] '{identifier}' is not verified. Its clone stays in '{repo_dir}'; "
        f"'pkgmgr delete {identifier}' removes it.",
        file=sys.stderr,
    )
    return False


def _provide(
    repo: Repository, identifier: str, repo_dir: str, options: CloneOptions
) -> bool:
    if os.path.exists(repo_dir):
        print(
            f"[INFO] Repository '{identifier}' already exists at '{repo_dir}'. "
            "Skipping clone."
        )
        return True
    if _clone(repo, identifier, repo_dir, options):
        return True
    return (
        options.mode == "ssh"
        and not options.silent
        and confirmed("Do you want to attempt HTTPS clone instead?")
        and _clone(repo, identifier, repo_dir, replace(options, mode="https"))
    )


def clone_repos(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    options: CloneOptions,
) -> bool:
    """
    Args:
        selected_repos: the repositories; one that is there already is skipped.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository.
        options: how to clone them.

    Returns:
        Whether every repository is there, verified if it was cloned now.
    """
    done = True
    for repo in selected_repos:
        identifier = get_repo_identifier(repo, all_repos)
        repo_dir = resolve_repo_dir(repositories_base_dir, repo)
        fresh = not os.path.exists(repo_dir)
        remembered = str(repo["clone_mode"]) if "clone_mode" in repo else USUAL_MODE
        how = replace(options, mode=options.mode or remembered)
        if not _provide(repo, identifier, repo_dir, how):
            done = False
            continue
        checks = fresh and not options.preview and not options.no_verification
        if checks and repo.get("verified"):
            done &= _accepted(repo, identifier, repo_dir)
    return done
