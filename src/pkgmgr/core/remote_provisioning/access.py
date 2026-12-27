from __future__ import annotations

from dataclasses import dataclass

from pkgmgr.core.credentials.resolver import ResolutionOptions, TokenResolver

from .http.errors import HttpError
from .providers.base import RemoteProvider
from .types import (
    AuthError,
    NetworkError,
    PermissionError,
    RemoteProvisioningError,
    RepoSpec,
)


@dataclass(frozen=True)
class AccessOptions:
    preview: bool = False
    interactive: bool = True
    allow_prompt: bool = True
    save_prompt_token_to_keyring: bool = True


USUAL = AccessOptions()
BODY_LENGTH = 200


def token_of(
    spec: RepoSpec,
    provider: RemoteProvider,
    options: AccessOptions,
    resolver: TokenResolver | None,
) -> str:
    """
    Args:
        spec: a repository on the host of the provider.
        provider: what talks to that host.
        options: who may be asked for a token.
        resolver: finds the token, None for the usual one.
    """
    found = (resolver or TokenResolver()).get_token(
        provider_kind=getattr(provider, "kind", "unknown"),
        host=spec.host,
        owner=spec.owner,
        options=ResolutionOptions(
            interactive=options.interactive,
            allow_prompt=options.allow_prompt,
            save_prompt_token_to_keyring=options.save_prompt_token_to_keyring,
        ),
    )
    return found.token


def named_error(exc: HttpError, host: str, token: str) -> RemoteProvisioningError:
    """
    Args:
        exc: the failed request.
        host: the server.
        token: what the request carried.

    Returns:
        The error for the user, with the start of the server's answer. The token
        is blanked out, because an answer can repeat the request.
    """
    message, body = (
        text.replace(token, "***") if token else text for text in (str(exc), exc.body)
    )
    if exc.status == 0:
        return NetworkError(f"Network error while talking to {host}: {message}")
    if exc.status == 401:
        return AuthError(f"Authentication failed for {host} (401).")
    if exc.status == 403:
        return PermissionError(f"Permission denied for {host} (403).")
    if len(body) > BODY_LENGTH:
        body = body[:BODY_LENGTH].rstrip() + "…"
    return NetworkError(
        f"HTTP error from {host}: status={exc.status}, message={message}, body={body}"
    )
