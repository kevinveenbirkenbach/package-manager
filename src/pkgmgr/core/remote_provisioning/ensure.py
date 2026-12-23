# src/pkgmgr/core/remote_provisioning/ensure.py
from __future__ import annotations

from dataclasses import dataclass

from pkgmgr.core.credentials.resolver import ResolutionOptions, TokenResolver

from .http.errors import HttpError
from .registry import ProviderRegistry, choose_provider
from .types import (
    AuthError,
    EnsureResult,
    NetworkError,
    PermissionError,
    ProviderHint,
    RepoSpec,
)


@dataclass(frozen=True)
class EnsureOptions:
    """Options controlling remote provisioning."""

    preview: bool = False
    interactive: bool = True
    allow_prompt: bool = True
    save_prompt_token_to_keyring: bool = True


def _raise_mapped_http_error(exc: HttpError, host: str) -> None:
    """Map HttpError into domain-specific error types."""
    if exc.status == 0:
        raise NetworkError(f"Network error while talking to {host}: {exc}") from exc
    if exc.status == 401:
        raise AuthError(f"Authentication failed for {host} (401).") from exc
    if exc.status == 403:
        raise PermissionError(f"Permission denied for {host} (403).") from exc

    raise NetworkError(
        f"HTTP error from {host}: status={exc.status}, message={exc}, body={exc.body}"
    ) from exc


def _would_create(spec: RepoSpec) -> EnsureResult:
    visibility = "private" if spec.private else "public"
    return EnsureResult(
        status="skipped",
        message=f"Preview: would create {spec.host}/{spec.owner}/{spec.name} as a "
        f"{visibility} repository if it does not exist yet.",
    )


def ensure_remote_repo(
    spec: RepoSpec,
    provider_hint: ProviderHint | None = None,
    options: EnsureOptions | None = None,
    registry: ProviderRegistry | None = None,
    token_resolver: TokenResolver | None = None,
) -> EnsureResult:
    """Ensure that the remote repository exists (create if missing).

    - Uses TokenResolver (ENV -> keyring -> prompt)
    - Selects provider via ProviderRegistry (or provider_hint override)
    - In preview mode it only says what it would do, without a token
    - Maps HTTP errors to domain-specific errors
    """
    opts = options or EnsureOptions()
    reg = registry or ProviderRegistry.default()
    resolver = token_resolver or TokenResolver()
    provider = choose_provider(reg, spec.host, provider_hint)

    if opts.preview:
        return _would_create(spec)

    token_opts = ResolutionOptions(
        interactive=opts.interactive,
        allow_prompt=opts.allow_prompt,
        save_prompt_token_to_keyring=opts.save_prompt_token_to_keyring,
    )
    token = resolver.get_token(
        provider_kind=getattr(provider, "kind", "unknown"),
        host=spec.host,
        owner=spec.owner,
        options=token_opts,
    )

    try:
        return provider.ensure_repo(token.token, spec)
    except HttpError as exc:
        _raise_mapped_http_error(exc, host=spec.host)
        return EnsureResult(status="failed", message="Unreachable error mapping.")
