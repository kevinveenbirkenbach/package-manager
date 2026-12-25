from __future__ import annotations

from pkgmgr.core.credentials.resolver import TokenResolver

from .access import USUAL, AccessOptions, named_error, token_of
from .http.errors import HttpError
from .registry import ProviderRegistry, choose_provider
from .types import EnsureResult, RepoSpec


def set_repo_visibility(
    spec: RepoSpec,
    *,
    private: bool,
    options: AccessOptions = USUAL,
    registry: ProviderRegistry | None = None,
    token_resolver: TokenResolver | None = None,
) -> EnsureResult:
    """
    Args:
        spec: a repository, which is never created here.
        private: whether it has to be private afterwards.
        options: whether this is a preview, which needs no token, and who may be
            asked for one.
        registry: the known providers.
        token_resolver: finds the token of the host.

    Returns:
        Whether it was changed, was so before or does not exist; for a preview what
        would be done.

    Raises:
        AuthError, PermissionError, NetworkError: the host refused it or does not
            answer.
    """
    provider = choose_provider(registry, spec.host)
    wanted = "private" if private else "public"
    if options.preview:
        return EnsureResult(
            status="skipped",
            message=f"Preview: would make {spec.host}/{spec.owner}/{spec.name} "
            f"{wanted}.",
        )

    token = token_of(spec, provider, options, token_resolver)
    try:
        current = provider.get_repo_private(token, spec)
        if current is None:
            return EnsureResult(status="notfound", message="Repository not found.")
        if bool(current) == private:
            return EnsureResult(status="noop", message=f"Repository already {wanted}.")
        provider.set_repo_private(token, spec, private=private)
    except HttpError as exc:
        raise named_error(exc, spec.host) from exc
    return EnsureResult(status="updated", message=f"Visibility updated to {wanted}.")
