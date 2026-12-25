from __future__ import annotations

from dataclasses import dataclass

from .providers.base import RemoteProvider
from .providers.gitea import GiteaProvider
from .providers.github import GitHubProvider
from .types import UnsupportedProviderError


@dataclass
class ProviderRegistry:
    providers: list[RemoteProvider]

    @classmethod
    def default(cls) -> ProviderRegistry:
        return cls(providers=[GitHubProvider(), GiteaProvider()])

    def resolve(self, host: str) -> RemoteProvider | None:
        for p in self.providers:
            try:
                if p.can_handle(host):
                    return p
            except (AttributeError, TypeError, ValueError):
                continue
        return None


def choose_provider(registry: ProviderRegistry | None, host: str) -> RemoteProvider:
    """
    Args:
        registry: the known providers, None for those that pkgmgr brings along.
        host: the host of the repository.

    Returns:
        The first provider that handles the host.

    Raises:
        UnsupportedProviderError: No provider handles the host.
    """
    provider = (registry or ProviderRegistry.default()).resolve(host)
    if provider is None:
        raise UnsupportedProviderError(f"No provider matched host: {host}")
    return provider
