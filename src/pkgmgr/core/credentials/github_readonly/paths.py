from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

from .gh import HOST
from .tokens import well_formed

OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?$")
HOSTS = "hosts.yml"


def config_home() -> Path:
    """
    Returns:
        $XDG_CONFIG_HOME, or ~/.config when it is unset or empty, as the XDG
        base directory specification defines.
    """
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def store_root() -> Path:
    """
    Returns:
        The directory holding one gh config dir per owner.
    """
    return config_home() / "pkgmgr" / "credentials" / "github-readonly"


def operator_dir() -> Path:
    """
    Returns:
        The operator's own gh config dir.
    """
    return config_home() / "gh"


def owner_login(value: str) -> str:
    """
    Args:
        value: a GitHub login as given.

    Returns:
        The login lower-cased, as GitHub matches logins case-insensitively.

    Raises:
        ValueError: when the value is no GitHub login.
    """
    if not OWNER.match(value):
        raise ValueError(
            f"{value!r} is no GitHub login (letters, digits and inner hyphens, "
            "1 to 39 characters)"
        )
    return value.lower()


def owner_dir(owner: str) -> Path:
    """
    Args:
        owner: a GitHub login.

    Returns:
        The gh config dir holding that owner's read-only token.

    Raises:
        ValueError: when owner is no GitHub login.
    """
    return store_root() / owner_login(owner)


def repo_owner(repo: str) -> str:
    """
    Args:
        repo: a repository as OWNER/REPO.

    Returns:
        Its owner, lower-cased.
    """
    return repo.split("/", 1)[0].lower()


def stored_owners() -> list[str]:
    """
    Returns:
        The owners with a config dir in the store, sorted.
    """
    root = store_root()
    if not root.is_dir():
        return []
    return sorted(
        path.name
        for path in root.iterdir()
        if path.is_dir() and OWNER.match(path.name) and path.name == path.name.lower()
    )


def stored_token(config_dir: Path) -> str:
    """
    Args:
        config_dir: a gh config dir.

    Returns:
        The github.com oauth_token in its hosts.yml, empty when there is
        none or it is no well-formed token.
    """
    try:
        data = yaml.safe_load((config_dir / HOSTS).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return ""
    host = data.get(HOST) if isinstance(data, dict) else None
    token = host.get("oauth_token") if isinstance(host, dict) else None
    return token if isinstance(token, str) and well_formed(token) else ""
