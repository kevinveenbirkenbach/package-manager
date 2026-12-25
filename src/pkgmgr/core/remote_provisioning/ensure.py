from __future__ import annotations

from pkgmgr.core.credentials.resolver import TokenResolver

from .access import USUAL, AccessOptions, named_error, token_of
from .http.errors import HttpError
from .registry import ProviderRegistry, choose_provider
from .types import EnsureResult, RepoSpec


def _would_create(spec: RepoSpec) -> EnsureResult:
    visibility = "private" if spec.private else "public"
    return EnsureResult(
        status="skipped",
        message=f"Preview: would create {spec.host}/{spec.owner}/{spec.name} as a "
        f"{visibility} repository if it does not exist yet.",
    )


def ensure_remote_repo(
    spec: RepoSpec,
    options: AccessOptions = USUAL,
    registry: ProviderRegistry | None = None,
    token_resolver: TokenResolver | None = None,
) -> EnsureResult:
    """
    Args:
        spec: the repository that has to be there afterwards.
        options: whether this is a preview, which needs no token, and who may be
            asked for one.
        registry: the known providers.
        token_resolver: finds the token of the host.

    Returns:
        Whether it was made or was there before; for a preview what would be done.

    Raises:
        AuthError, PermissionError, NetworkError: the host refused it or does not
            answer.
    """
    provider = choose_provider(registry, spec.host)
    if options.preview:
        return _would_create(spec)

    token = token_of(spec, provider, options, token_resolver)
    try:
        return provider.ensure_repo(token, spec)
    except HttpError as exc:
        raise named_error(exc, spec.host) from exc
