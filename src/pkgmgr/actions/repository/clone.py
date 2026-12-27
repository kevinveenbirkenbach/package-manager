from __future__ import annotations

import os
import pwd
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from pkgmgr.actions.mirror.git_remote import build_default_ssh_url
from pkgmgr.actions.repository.guards.signed import (
    NoSignedStateError,
    UnsignedExit,
    check_out_signed,
)
from pkgmgr.core.git.commands import GitCloneError
from pkgmgr.core.git.commands import clone as git_clone
from pkgmgr.core.git.urls import redact_urls
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier
from pkgmgr.core.repository.signed_state import followed_keys
from pkgmgr.core.repository.verify import verify_repository
from pkgmgr.core.text import visible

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
        no_verification: take the newest commit of each clone, whatever its
            `verified` entry pins. When that pins keys and no commit, a signed
            state still has to exist.
        extra_args: more arguments for `git clone`.
        silent: ask nothing. HTTPS does not replace a failed SSH clone then, and
            a clone that is not what its entry pins is refused.
    """

    mode: str | None
    preview: bool
    no_verification: bool
    extra_args: Sequence[str] = ()
    silent: bool = False


def foreign_folder(path: str) -> str:
    """
    Args:
        path: a folder, or a link to one.

    Returns:
        Why pkgmgr does not use it: it belongs to somebody else on this computer.
        "" when it is not there, or belongs to the user, to root or to whoever
        called sudo.
    """
    own = {"0", str(os.geteuid())}
    if os.geteuid() == 0 and "SUDO_UID" in os.environ:
        own.add(os.environ["SUDO_UID"])
    for place in filter(os.path.lexists, (path, os.path.realpath(path))):
        owner = os.lstat(place).st_uid
        if str(owner) in own:
            continue
        try:
            name = pwd.getpwuid(owner).pw_name
        except KeyError:
            name = f"with the id {owner}"
        return (
            f"'{visible(place)}' belongs to the user {name}, not to you. Move it "
            "away, or read what it holds and then make it yours with chown."
        )
    return ""


def _build_clone_url(repo: Repository, clone_mode: str | None) -> str | None:
    if clone_mode == "ssh":
        return build_default_ssh_url(repo)
    if repo.get("replacement"):
        return f"https://{repo['replacement']}.git"
    parts = [str(repo.get(key) or "") for key in ("provider", "account", "repository")]
    return f"https://{'/'.join(parts)}.git" if all(parts) else None


def _later(repo: Repository, options: CloneOptions) -> list[str]:
    """
    Args:
        repo: the repository's config entry.
        options: how to clone it.

    Returns:
        What makes git check nothing out when the entry pins keys. It is there
        twice behind foreign arguments, because the last of those may be an
        option without its value and take one.
    """
    if not followed_keys(repo):
        return []
    return ["--no-checkout"] * (2 if options.extra_args else 1)


def _clone(
    repo: Repository, identifier: str, repo_dir: str, options: CloneOptions, place: str
) -> bool:
    """
    Args:
        repo: the repository's config entry.
        identifier: its name for the output.
        repo_dir: where the checkout belongs.
        options: how to clone it.
        place: where git puts it, repo_dir itself or a folder that waits there.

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
        f"from {redact_urls(url)} into '{repo_dir}'."
    )
    depth = ["--depth", "1", "--single-branch"] if options.mode == "shallow" else []
    arguments = [*depth, *options.extra_args, *_later(repo, options), url, place]
    parent_dir = os.path.dirname(repo_dir)
    if not options.preview:
        os.makedirs(parent_dir, exist_ok=True)
    try:
        git_clone(arguments, cwd=parent_dir, preview=options.preview)
    except GitCloneError as exc:
        print(f"[WARNING] {label} clone failed for '{identifier}': {exc}")
        return False
    return True


def _accepted(
    repo: Repository, identifier: str, place: str, options: CloneOptions
) -> bool:
    """
    Args:
        repo: the repository's config entry.
        identifier: its name for the output.
        place: its fresh clone.
        options: how it was cloned.

    Returns:
        Whether the fresh clone is what the config pins, or the user takes it
        anyway. One that pins keys gets its newest signed state here.
    """
    if followed_keys(repo):
        return check_out_signed(repo, identifier, place, options.no_verification)
    verified_ok, errors, _commit_hash, _signing_key = verify_repository(repo, place)
    if verified_ok:
        return True
    print(f"Warning: Verification failed for {identifier} after cloning:")
    for err in errors:
        print(f"  - {err}")
    if not options.silent and confirmed("Proceed anyway?"):
        return True
    print(
        f"[ERROR] '{identifier}' is not what the config pins, so nothing of it stays "
        f"here. Use 'pkgmgr clone --no-verification {identifier}' to take it as it is.",
        file=sys.stderr,
    )
    return False


def _checked(repo: Repository, options: CloneOptions) -> bool:
    """
    Args:
        repo: the repository's config entry.
        options: how to clone it.

    Returns:
        Whether the fresh clone has to pass _accepted. One that pins keys and no
        commit always has to, because a signed state must exist.
    """
    if followed_keys(repo):
        return True
    return bool(repo.get("verified")) and not options.no_verification


def _provide(
    repo: Repository, identifier: str, repo_dir: str, options: CloneOptions, place: str
) -> bool:
    if _clone(repo, identifier, repo_dir, options, place):
        return True
    https = replace(options, mode="https")
    return (
        options.mode == "ssh"
        and not options.silent
        and confirmed("Do you want to attempt HTTPS clone instead?")
        and _clone(repo, identifier, repo_dir, https, place)
    )


def _provide_checked(
    repo: Repository, identifier: str, repo_dir: str, options: CloneOptions
) -> bool:
    """
    Returns:
        Whether the repository is in repo_dir now. It waits beside it until it is
        accepted, and a refused one is deleted.
    """
    parent_dir = os.path.dirname(repo_dir)
    os.makedirs(parent_dir, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".pkgmgr-", dir=parent_dir) as waiting:
        place = os.path.join(waiting, os.path.basename(repo_dir))
        accepted = _provide(repo, identifier, repo_dir, options, place) and _accepted(
            repo, identifier, place, options
        )
        if accepted:
            os.rename(place, repo_dir)
    return accepted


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

    Raises:
        UnsignedExit: one has no signed state. The others had their turn.
    """
    done, unsigned = True, False
    for repo in selected_repos:
        identifier = get_repo_identifier(repo, all_repos)
        repo_dir = resolve_repo_dir(repositories_base_dir, repo)
        if os.path.exists(repo_dir):
            print(
                f"[INFO] Repository '{identifier}' already exists at '{repo_dir}'. "
                "Skipping clone."
            )
            continue
        remembered = str(repo["clone_mode"]) if "clone_mode" in repo else USUAL_MODE
        how = replace(options, mode=options.mode or remembered)
        if options.preview or not _checked(repo, options):
            done &= _provide(repo, identifier, repo_dir, how, repo_dir)
            continue
        try:
            done &= _provide_checked(repo, identifier, repo_dir, how)
        except NoSignedStateError:
            unsigned = True
    if unsigned:
        raise UnsignedExit
    return done
