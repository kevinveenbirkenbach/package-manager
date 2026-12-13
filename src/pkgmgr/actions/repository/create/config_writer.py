from __future__ import annotations

import os
from typing import Any

import yaml

from pkgmgr.core.command.alias import generate_alias
from pkgmgr.core.config.save import save_user_config

Repository = dict[str, Any]


def _port_key(port: object) -> str:
    """
    Args:
        port: a port as configured or parsed; None, empty, text or a number.

    Returns:
        The port without leading zeros, so '02222' and 2222 compare equal,
        or '' when there is no port.
    """
    text = str(port or "")
    return str(int(text)) if text.isdecimal() else text


def _configured(
    repositories: list[Repository], host: str, port: str | None, owner: str, name: str
) -> Repository | None:
    """
    Args:
        repositories: the merged configuration's repository entries.
        host: provider host of the identifier.
        port: its port, or None.
        owner: its account.
        name: its repository name.

    Returns:
        The entry for host/owner/name, or None when there is none.

    Raises:
        SystemExit: when that entry has another port; both would share one
            target directory.
    """
    for repo in repositories:
        if (repo.get("provider"), repo.get("account"), repo.get("repository")) != (
            host,
            owner,
            name,
        ):
            continue
        if _port_key(repo.get("port")) != _port_key(port):
            raise SystemExit(
                f"[ERROR] {host}/{owner}/{name} is already configured "
                f"with port {repo.get('port')!r}, not {port!r}. Both "
                "would share one target directory."
            )
        return repo
    return None


class ConfigRepoWriter:
    def __init__(
        self,
        *,
        config_merged: dict[str, Any],
        user_config_path: str,
        bin_dir: str,
    ):
        self.config_merged = config_merged
        self.user_config_path = user_config_path
        self.bin_dir = bin_dir

    def ensure_repo_entry(
        self,
        *,
        host: str,
        port: str | None,
        owner: str,
        name: str,
        homepage: str,
        preview: bool,
    ) -> Repository:
        repositories = self.config_merged.setdefault("repositories", [])
        existing = _configured(repositories, host, port, owner, name)
        if existing is not None:
            return existing

        existing_aliases: set[str] = {
            str(r.get("alias")) for r in repositories if r.get("alias")
        }

        repo: Repository = {
            "provider": host,
            "port": port,
            "account": owner,
            "repository": name,
            "homepage": homepage,
            "alias": generate_alias(
                {
                    "repository": name,
                    "provider": host,
                    "account": owner,
                },
                self.bin_dir,
                existing_aliases=existing_aliases,
            ),
            "verified": {},
        }

        if preview:
            print(f"[Preview] Would add repository to config: {repo}")
            return repo

        if os.path.exists(self.user_config_path):
            with open(self.user_config_path, encoding="utf-8") as f:
                user_cfg = yaml.safe_load(f) or {}
        else:
            user_cfg = {}

        user_cfg.setdefault("repositories", []).append(repo)
        save_user_config(user_cfg, self.user_config_path)

        repositories.append(repo)
        print(f"[INFO] Added repository to configuration: {host}/{owner}/{name}")

        return repo
