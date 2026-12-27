from __future__ import annotations

import os
import sys
from argparse import Namespace

from pkgmgr.actions.config.entries import (
    BELONGS_TO_ALL,
    Repository,
    entry_of,
    keep,
    known_entry,
    stop_if_refused,
)
from pkgmgr.actions.config.folders import folder_parts, short
from pkgmgr.actions.repository.clone import CloneOptions, clone_repos
from pkgmgr.actions.repository.create.parser import parse_identifier
from pkgmgr.actions.repository.guards.signed import UnsignedExit
from pkgmgr.core.config.load import _repo_key, _spelled_key
from pkgmgr.core.git.urls import is_address, shown
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import full_identifier
from pkgmgr.core.repository.selected import get_selected_repos


def _addressed(address: str, known: list[Repository], mode: str | None) -> Repository:
    """
    Args:
        address: an address as it was typed.
        known: the entries of the config and those of the addresses before it.
        mode: the value of --clone-mode, None without it.

    Returns:
        The entry of the config, for this run with the way to clone that the
        address says, or a new one. A new one does not remember https when
        --clone-mode asked for ssh.

    Raises:
        ValueError: the address is refused.
    """
    parts = parse_identifier(address)
    entry = entry_of(parts)
    found = known_entry(entry, known)
    if found:
        return {**found, "clone_mode": "https" if parts.https else "ssh"}
    if mode == "ssh":
        entry.pop("clone_mode", None)
    return entry


def _all_addressed(
    addresses: list[str], repositories: list[Repository], mode: str | None
) -> list[Repository]:
    """
    Args:
        addresses: addresses as they were typed.
        repositories: the entries of the config.
        mode: as _addressed takes it.

    Returns:
        The entry of each address, one for each repository.

    Raises:
        SystemExit: with code 2 when one is refused; stderr names each of them.
    """
    chosen: dict[tuple[str, str, str], Repository] = {}
    refused: list[str] = []
    for address in addresses:
        try:
            repo = _addressed(address, [*chosen.values(), *repositories], mode)
        except ValueError as error:
            refused.append(f"{shown(address)}: {error}")
        else:
            chosen.setdefault(_spelled_key(repo), repo)
    stop_if_refused("clone", refused)
    return list(chosen.values())


def _named(
    args: Namespace, names: list[str], repositories: list[Repository]
) -> list[Repository]:
    """
    Args:
        args: the parsed arguments of `clone`.
        names: its identifiers that are no address.
        repositories: the entries of the config.

    Returns:
        The repositories that names and filters select.

    Raises:
        SystemExit: with code 2 when a name is not one repository. For one that
            looks like an address without https:// stderr says what to type.
    """
    try:
        return get_selected_repos(
            Namespace(**{**vars(args), "identifiers": names}), repositories
        )
    except SystemExit:
        known = {full_identifier(repo) for repo in repositories}
        for name in names:
            if name.count("/") == 2 and name not in known:
                print(
                    "A repository that is not in the config needs https:// in "
                    f"front: `pkgmgr clone https://{shown(name)}`.",
                    file=sys.stderr,
                )
        raise


def select_for_clone(
    args: Namespace, repositories: list[Repository]
) -> list[Repository]:
    """
    Args:
        args: the parsed arguments of `clone`.
        repositories: the entries of the config.

    Returns:
        The repositories to clone, first those of the addresses, each once. One
        that the config does not know yet has a new entry.

    Raises:
        SystemExit: with code 2 when an address is refused, or as _named.
    """
    addresses = [word for word in args.identifiers if is_address(word)]
    names = [word for word in args.identifiers if word not in addresses]
    chosen = _all_addressed(addresses, repositories, args.clone_mode)
    if names or not addresses:
        chosen += _named(args, names, repositories)
    return chosen


def _free_or_its_clone(repo: Repository, place: str) -> bool:
    """
    Args:
        repo: a new entry.
        place: the folder that its clone gets.

    Returns:
        Whether nothing is there or a clone of this repository; something else
        is named on stderr.
    """
    if not os.path.lexists(place):
        return True
    try:
        if _repo_key(entry_of(folder_parts(place))) == _repo_key(repo):
            return True
        problem = "is a clone of another repository"
    except ValueError as error:
        problem = str(error)
    print(
        f"[ERROR] clone: {short(place)} is there already and {problem}. "
        f"{full_identifier(repo)} was not added. Move or rename what is there, then "
        "run the command again.",
        file=sys.stderr,
    )
    return False


def clone_and_keep(
    selected: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    options: CloneOptions,
    user_config_path: str,
) -> bool:
    """
    Args:
        selected: the repositories to clone.
        repositories_base_dir: the directory of the repositories.
        all_repos: the entries of the config.
        options: how to clone them.
        user_config_path: the user config. It gets the entry of a repository
            that the config does not know, once its clone is there.

    Returns:
        Whether every repository is there.
    """
    known = {_repo_key(repo) for repo in all_repos}
    added: list[str] = []
    done = True
    for repo in selected:
        new = _repo_key(repo) not in known
        place = resolve_repo_dir(repositories_base_dir, repo)
        there = not new or _free_or_its_clone(repo, place)
        try:
            there = there and clone_repos(
                [repo], repositories_base_dir, all_repos, options
            )
        except UnsignedExit:
            there = False
        done &= there
        if new and there:
            keep([repo], user_config_path, options.preview)
            added.append(f"[OK]    {full_identifier(repo)}")
    if added and not options.preview:
        print(*added, BELONGS_TO_ALL, sep="\n")
    return done
