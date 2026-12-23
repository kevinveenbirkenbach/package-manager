# src/pkgmgr/core/remote_provisioning/providers/gitea.py
from __future__ import annotations

from .base import RemoteProvider


class GiteaProvider(RemoteProvider):
    """Gitea provider using Gitea REST API v1."""

    kind = "gitea"

    def can_handle(self, host: str) -> bool:
        """
        Heuristic host match:
        - Acts as a fallback provider for self-hosted setups.
        - Must NOT claim GitHub hosts.
        - If you add more providers later, tighten this heuristic or use provider hints.
        """
        h = host.lower()
        return not (h in ("github.com", "api.github.com") or h.endswith(".github.com"))

    @staticmethod
    def _api_base(host: str) -> str:
        return f"{RemoteProvider._api_base(host)}/api/v1"

    def _headers(self, token: str) -> dict[str, str]:
        """
        Gitea commonly supports:
          Authorization: token <TOKEN>
        Newer versions may also accept Bearer tokens, but "token" is broadly compatible.
        """
        return {
            "Authorization": f"token {token}",
            "Accept": "application/json",
            "User-Agent": "pkgmgr",
        }
