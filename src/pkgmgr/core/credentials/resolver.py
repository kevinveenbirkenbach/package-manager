# src/pkgmgr/core/credentials/resolver.py
from __future__ import annotations

import sys
from dataclasses import dataclass, replace

from .providers.env import EnvTokenProvider
from .providers.gh import GhTokenProvider
from .providers.keyring import KeyringTokenProvider
from .providers.prompt import PromptTokenProvider
from .store_keys import env_var_candidates
from .types import (
    CredentialError,
    KeyringOperationError,
    KeyringUnavailableError,
    NoCredentialsError,
    TokenRequest,
    TokenResult,
)
from .validate import validate_token


def _checked(found: TokenResult | None) -> TokenResult | None:
    """
    Args:
        found: what a provider found, None for nothing.

    Returns:
        found itself.

    Raises:
        CredentialError: the token holds whitespace or control characters.
    """
    if found and (" " in found.token or not found.token.isprintable()):
        raise CredentialError(
            f"Refused the token from {found.source}: it contains whitespace or "
            "control characters. Give the token alone, on one line."
        )
    return found


def _accepted(request: TokenRequest, found: TokenResult) -> bool:
    """
    Returns:
        False only for a token the host rejects; True when it cannot tell.
    """
    kind, host = request.provider_kind, request.host
    return validate_token(kind, host, found.token) is not False


def _missing(request: TokenRequest) -> NoCredentialsError:
    """
    Returns:
        The error for a request no source has a token for.
    """
    names = env_var_candidates(request.provider_kind, request.host, None)
    sources = [f"the environment variable {names[0]}"] if names else []
    sources.append("the keyring")
    if request.provider_kind == "github":
        sources.append("gh auth")
    owner = f" (owner: {request.owner})" if request.owner else ""
    return NoCredentialsError(
        f"No token available for {request.provider_kind}@{request.host}{owner}. "
        f"Provide it via {' or '.join(sources)}."
    )


@dataclass(frozen=True)
class ResolutionOptions:
    """
    Controls token resolution behavior.

    Attributes:
        interactive: somebody can answer a prompt.
        allow_prompt: ask for a token that no source has.
        save_prompt_token_to_keyring: keep the answer in the keyring.
        quiet: do not warn that the keyring cannot be read.
    """

    interactive: bool = True
    allow_prompt: bool = True
    save_prompt_token_to_keyring: bool = True
    quiet: bool = False


class TokenResolver:
    """
    Resolve tokens for provider APIs using the following policy:

    0) ENV (explicit user intent) -> return as-is (do NOT persist)
    1) GitHub CLI (gh)            -> return unless the host rejects the token
    2) Keyring                    -> the entry of the owner, else the one
                                    without an owner; return the first one the
                                    host does not reject
    3) Prompt                     -> prompt and (optionally) store in keyring
                                    under the owner, OVERWRITING its entry

    Notes:
    - Keyring requires python-keyring.
    - Token validation is provider-specific (currently GitHub cloud). Only a 401
      rejects a token; without a clear answer the stored token is used.
    - A token with whitespace or control characters is refused, whatever its
      source.
    """

    def __init__(self) -> None:
        self._env = EnvTokenProvider()
        self._gh = GhTokenProvider()
        self._keyring = KeyringTokenProvider()
        self._prompt = PromptTokenProvider()
        self._warned_keyring: bool = False

    def _warn_keyring_unavailable(self, exc: Exception) -> None:
        if self._warned_keyring:
            return
        self._warned_keyring = True

        msg = str(exc).strip() or "Keyring is unavailable."
        print("[WARN] Keyring support is not available.", file=sys.stderr)
        print(f"       {msg}", file=sys.stderr)
        print("       Tokens will NOT be persisted securely.", file=sys.stderr)
        print(file=sys.stderr)
        print(
            "       To enable secure token storage, install python-keyring:",
            file=sys.stderr,
        )
        print("         pip install keyring", file=sys.stderr)
        print(file=sys.stderr)
        print("       Or install via system packages:", file=sys.stderr)
        print("         sudo apt install python3-keyring", file=sys.stderr)
        print("         sudo pacman -S python-keyring", file=sys.stderr)
        print("         sudo dnf install python3-keyring", file=sys.stderr)
        print(file=sys.stderr)

    def _prompt_and_maybe_store(
        self,
        request: TokenRequest,
        opts: ResolutionOptions,
    ) -> TokenResult | None:
        """
        Prompt for a token and optionally store it in keyring.
        If keyring is unavailable, still return the token for this run.
        """
        if not (opts.interactive and opts.allow_prompt):
            return None

        prompt_res = _checked(self._prompt.get(request))
        if not prompt_res:
            return None

        if opts.save_prompt_token_to_keyring:
            try:
                self._keyring.set(request, prompt_res.token)  # overwrite is fine
            except KeyringUnavailableError as exc:
                self._warn_keyring_unavailable(exc)
            except KeyringOperationError:
                # Storing failed; the token is still valid for this run.
                pass

        return prompt_res

    def _stored(self, request: TokenRequest, quiet: bool) -> TokenResult | None:
        """
        Returns:
            The keyring token of the owner, else the one without an owner,
            whichever the host does not reject; None when there is none or
            the keyring cannot be read.
        """
        try:
            for entry in dict.fromkeys((request, replace(request, owner=None))):
                found = _checked(self._keyring.get(entry))
                if found and _accepted(request, found):
                    return found
        except KeyringUnavailableError as exc:
            if not quiet:
                self._warn_keyring_unavailable(exc)
        except KeyringOperationError:
            return None
        return None

    def get_token(
        self,
        provider_kind: str,
        host: str,
        owner: str | None = None,
        options: ResolutionOptions | None = None,
    ) -> TokenResult:
        opts = options or ResolutionOptions()
        request = TokenRequest(provider_kind=provider_kind, host=host, owner=owner)

        env_res = _checked(self._env.get(request))
        if env_res:
            return env_res

        gh_res = _checked(self._gh.get(request))
        if gh_res and _accepted(request, gh_res):
            return gh_res

        found = self._stored(request, opts.quiet) or self._prompt_and_maybe_store(
            request, opts
        )
        if found:
            return found

        raise _missing(request)
