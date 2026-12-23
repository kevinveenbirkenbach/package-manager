# src/pkgmgr/core/remote_provisioning/providers/github.py
from __future__ import annotations

from .base import RemoteProvider


class GitHubProvider(RemoteProvider):
    """GitHub provider using GitHub REST API."""

    kind = "github"

    def can_handle(self, host: str) -> bool:
        h = host.lower()
        return h in ("github.com", "api.github.com") or h.endswith(".github.com")

    @staticmethod
    def _api_base(host: str) -> str:
        """
        GitHub API base:
        - Public GitHub: https://api.github.com
        - GitHub Enterprise Server: https://<host>/api/v3
        """
        h = host.lower()
        if h in ("github.com", "api.github.com"):
            return "https://api.github.com"

        # Enterprise instance:
        if host.startswith(("http://", "https://")):
            return host.rstrip("/") + "/api/v3"
        return f"https://{host}/api/v3"

    def _headers(self, token: str) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "pkgmgr",
        }
