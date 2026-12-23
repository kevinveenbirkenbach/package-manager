# src/pkgmgr/core/credentials/store_keys.py
from __future__ import annotations

import re
from dataclasses import dataclass

FIXED_HOSTS = {"github": "github.com", "pypi": "pypi.org"}
SPELLABLE_HOST = re.compile(r"[a-z0-9]+(?:(?:[.:]|-+)[a-z0-9]+)*")


@dataclass(frozen=True)
class KeyringKey:
    """Keyring address for a token."""

    service: str
    username: str


def build_keyring_key(provider_kind: str, host: str, owner: str | None) -> KeyringKey:
    """Build a stable keyring key.

    - service: "pkgmgr:<provider>"
    - username: "<host>|<owner>" or "<host>|-"
    """
    provider_kind = str(provider_kind).strip().lower()
    host = str(host).strip()
    owner_part = str(owner).strip() if owner else "-"
    return KeyringKey(
        service=f"pkgmgr:{provider_kind}", username=f"{host}|{owner_part}"
    )


def env_var_candidates(provider_kind: str, host: str, owner: str | None) -> list[str]:
    """
    Args:
        provider_kind: the provider, e.g. github, gitea or pypi.
        host: the host the token is sent to.
        owner: the account the token is for, None for any.

    Returns:
        The environment variables whose token may go to host, the most
        specific first. A name without a host, or with an owner behind it,
        counts for the provider's fixed host only. Every other host needs a
        name that spells it, "." as "_", "-" as "__" and ":" as "___"; a
        host this cannot tell from another one has no variable.
    """
    kind = str(provider_kind).strip().lower()
    host = str(host).strip().lower()
    part = re_sub_non_alnum(kind.upper())
    generic = [f"PKGMGR_{part}_TOKEN", f"PKGMGR_TOKEN_{part}"]
    spelled = host.upper().replace("-", "__").replace(".", "_").replace(":", "___")
    named = [f"{name}_{spelled}" for name in generic if SPELLABLE_HOST.fullmatch(host)]
    if host != FIXED_HOSTS.get(kind):
        return named
    owner_part = re_sub_non_alnum(str(owner or "").strip().upper())
    owned = [f"{name}_{owner_part}" for name in named if owner_part]
    bare = ["PKGMGR_TOKEN"] if kind == "github" else []
    return [*owned, *named, *generic, *bare]


def re_sub_non_alnum(value: str) -> str:
    """Normalize to an uppercase env-var friendly token (A-Z0-9_)."""
    return re.sub(r"[^A-Z0-9]+", "_", value).strip("_")
