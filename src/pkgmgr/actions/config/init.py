from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

from pkgmgr.core.command.alias import generate_alias
from pkgmgr.core.config.save import save_user_config
from pkgmgr.core.git.queries import get_latest_commit


def _folders(path: str) -> list[str]:
    return [name for name in os.listdir(path) if os.path.isdir(f"{path}/{name}")]


def _repositories_below(base_dir: str) -> Iterator[tuple[str, str, str]]:
    """
    Args:
        base_dir: the repositories base directory.

    Returns:
        Provider, account and name of each repository folder. Each provider and
        account is printed when its turn comes.
    """
    for provider in _folders(base_dir):
        print(f"[SCAN] Provider: {provider}")
        for account in _folders(f"{base_dir}/{provider}"):
            print(f"[SCAN]   Account: {account}")
            for name in _folders(f"{base_dir}/{provider}/{account}"):
                yield provider, account, name
            print()


def _new_entry(
    key: tuple[str, str, str], repo_path: str, bin_dir: str, aliases: set[str]
) -> dict[str, Any]:
    """
    Args:
        key: provider, account and name of the repository.
        repo_path: its folder.
        bin_dir: the directory of the command links.
        aliases: the aliases in use; the new one is added.

    Returns:
        The entry for the user configuration.
    """
    print(f"[ADD]      {'/'.join(key)}")
    verified_commit = get_latest_commit(repo_path)
    if verified_commit:
        print(f"[INFO]       Latest commit: {verified_commit}")
    else:
        print("[WARN]       Could not read commit (not a git repo or no commits).")

    place = dict(zip(("provider", "account", "repository"), key))
    alias = generate_alias(place, bin_dir, aliases)
    aliases.add(alias)
    print(f"[INFO]       Alias generated: {alias}")
    return {
        **place,
        "verified": {"commit": verified_commit} if verified_commit else {},
        "ignore": True,
        "alias": alias,
    }


def _scan(
    base_dir: str,
    default_keys: set[tuple],
    existing_keys: set[tuple],
    bin_dir: str,
    aliases: set[str],
) -> tuple[int, list[dict[str, Any]]]:
    """
    Args:
        base_dir: the repositories base directory.
        default_keys: the repositories that the defaults know.
        existing_keys: the repositories that the user configuration knows.
        bin_dir: the directory of the command links.
        aliases: the aliases in use; the new ones are added.

    Returns:
        How many repositories lie there, and an entry for each unknown one.
    """
    scanned, new_entries = 0, []
    for key in _repositories_below(base_dir):
        scanned += 1
        if key in default_keys:
            print(f"[SKIP]     (defaults)       {'/'.join(key)}")
        elif key in existing_keys:
            print(f"[SKIP]     (user-config)    {'/'.join(key)}")
        else:
            repo_path = os.path.join(base_dir, *key)
            new_entries.append(_new_entry(key, repo_path, bin_dir, aliases))
    return scanned, new_entries


def config_init(
    user_config: dict[str, Any],
    defaults_config: dict[str, Any],
    bin_dir: str,
    user_config_path: str,
) -> None:
    """
    Args:
        user_config: what the user has configured; it gets the missing entries.
        defaults_config: the merged config, which names the base directory.
        bin_dir: the directory of the links.
        user_config_path: the file that is written when entries are new.

    Raises:
        RuntimeError: the base directory does not exist.
    """

    print("============================================================")
    print("[INIT] Writing user configuration to:")
    print(f"       {user_config_path}")
    print("============================================================")

    repositories_base_dir = os.path.expanduser(
        defaults_config["directories"]["repositories"]
    )

    print("[INIT] Scanning repository base directory:")
    print(f"       {repositories_base_dir}")
    print()

    if not os.path.isdir(repositories_base_dir):
        raise RuntimeError(
            f"The base directory {repositories_base_dir} does not exist. "
            "Create it, or set `directories.repositories` with `pkgmgr config edit`."
        )

    default_keys = {
        (entry.get("provider"), entry.get("account"), entry.get("repository"))
        for entry in defaults_config.get("repositories", [])
    }
    existing_keys = {
        (entry.get("provider"), entry.get("account"), entry.get("repository"))
        for entry in user_config.get("repositories", [])
    }
    existing_aliases = {
        entry.get("alias")
        for entry in user_config.get("repositories", [])
        if entry.get("alias")
    }

    scanned, new_entries = _scan(
        repositories_base_dir, default_keys, existing_keys, bin_dir, existing_aliases
    )

    print("============================================================")
    print(f"[DONE] Scanned repositories:  {scanned}")
    print(f"[DONE] Skipped (known):       {scanned - len(new_entries)}")
    print(f"[DONE] New entries discovered: {len(new_entries)}")
    print("============================================================")

    if new_entries:
        user_config.setdefault("repositories", []).extend(new_entries)
        save_user_config(user_config, user_config_path)
        print("[SAVE] Wrote user configuration to:")
        print(f"       {user_config_path}")
    else:
        print("[INFO] No new repositories were added.")

    print("============================================================")
