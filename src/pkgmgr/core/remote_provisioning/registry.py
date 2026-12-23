# src/pkgmgr/core/remote_provisioning/registry.py
from __future__ import annotations

from dataclasses import dataclass

from .providers.base import RemoteProvider
from .providers.gitea import GiteaProvider
from .providers.github import GitHubProvider
from .types import ProviderHint, UnsupportedProviderError


@dataclass
class ProviderRegistry:
    """Resolve the correct provider implementation for a host."""

    providers: list[RemoteProvider]

    @classmethod
    def default(cls) -> ProviderRegistry:
        # Order matters: more specific providers first; fallback providers last.
        return cls(providers=[GitHubProvider(), GiteaProvider()])

    def resolve(self, host: str) -> RemoteProvider | None:
        for p in self.providers:
            try:
                if p.can_handle(host):
                    return p
            except (AttributeError, TypeError, ValueError):
                continue
        return None


def choose_provider(
    registry: ProviderRegistry, host: str, hint: ProviderHint | None
) -> RemoteProvider:
    """
    Args:
        registry: the known providers.
        host: the host of the repository.
        hint: the kind of provider to use whatever the host is, or None.

    Returns:
        The provider of the kind that the hint names, else the first one that
        handles the host.

    Raises:
        UnsupportedProviderError: No provider handles the host.
    """
    kind = hint.kind.strip().lower() if hint and hint.kind else ""
    for provider in registry.providers:
        if kind and getattr(provider, "kind", "").lower() == kind:
            return provider
    provider = registry.resolve(host)
    if provider is None:
        raise UnsupportedProviderError(f"No provider matched host: {host}")
    return provider
