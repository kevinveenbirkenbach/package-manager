from __future__ import annotations

import sys
from typing import Any

import yaml

from pkgmgr.actions.config.add import _load_user_config
from pkgmgr.actions.repository.create.config_writer import _port_key
from pkgmgr.actions.repository.create.model import RepoParts
from pkgmgr.core.config.load import _repo_key, _spelled_key
from pkgmgr.core.config.save import save_user_config, user_config_lock

Repository = dict[str, Any]

SSH_PORT = 22
BELONGS_TO_ALL = """
New entries belong to --all now:
`pkgmgr install --all` runs their code, and
`pkgmgr pull --all` runs git in their folders.
Keep one out with
`pkgmgr config ignore NAME --set true`."""


def entry_of(parts: RepoParts) -> Repository:
    """
    Args:
        parts: what an address names.

    Returns:
        The config entry for it, which pins nothing and has no alias.
    """
    entry: Repository = {
        "provider": parts.host,
        "account": parts.owner,
        "repository": parts.name,
    }
    if parts.port:
        entry["port"] = parts.port
    if parts.https:
        entry["clone_mode"] = "https"
    return entry


def known_entry(entry: Repository, repositories: list[Repository]) -> Repository | None:
    """
    Args:
        entry: an entry from entry_of.
        repositories: the entries of the merged config.

    Returns:
        The entry of the config for the same repository, None without one. Of two
        that differ in capital letters the one that is spelled the same.

    Raises:
        ValueError: that one has another port, so it is another server.
    """
    same = [repo for repo in repositories if _repo_key(repo) == _repo_key(entry)]
    if not same:
        return None
    exact = [repo for repo in same if _spelled_key(repo) == _spelled_key(entry)]
    found = [*exact, *same][0]
    port = _port_key(found.get("port") or SSH_PORT)
    if entry.get("port") and _port_key(entry["port"]) != port:
        raise ValueError(f"The config knows this repository with the port {port}.")
    return found


def stop_if_refused(command: str, refused: list[str]) -> None:
    """
    Args:
        command: the command, such as `clone`.
        refused: each argument that it refuses, as a message may show it, with
            the reason.

    Raises:
        SystemExit: with code 2 when there is one, after stderr named each.
    """
    if not refused:
        return
    print(
        *(f"[ERROR] {command}: {text}" for text in refused),
        "Nothing was changed. Correct what is named above or leave it out, then run "
        "the command again.",
        sep="\n",
        file=sys.stderr,
    )
    sys.exit(2)


def keep(entries: list[Repository], user_config_path: str, preview: bool) -> None:
    """
    Args:
        entries: the new entries.
        user_config_path: the user config, which gets those it lacks.
        preview: print the entries and write nothing.
    """
    if preview:
        print("[PREVIEW] Would add to the user config:")
        print(yaml.safe_dump(entries, sort_keys=False, allow_unicode=True), end="")
        return
    with user_config_lock(user_config_path):
        user_config = _load_user_config(user_config_path)
        there = {_repo_key(repo) for repo in user_config["repositories"]}
        missing = [entry for entry in entries if _repo_key(entry) not in there]
        if missing:
            user_config["repositories"].extend(missing)
            save_user_config(user_config, user_config_path)
