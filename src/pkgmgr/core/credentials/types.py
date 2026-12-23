# src/pkgmgr/core/credentials/types.py
from __future__ import annotations

from dataclasses import dataclass


class CredentialError(RuntimeError):
    """Base class for credential resolution errors."""


class NoCredentialsError(CredentialError):
    """Raised when no usable credential could be resolved."""


class KeyringUnavailableError(CredentialError):
    """Raised when keyring is requested but no backend is available."""


class KeyringOperationError(CredentialError):
    """Raised when a keyring read or write fails inside the backend."""


@dataclass(frozen=True)
class TokenRequest:
    """Parameters describing which token we need."""

    provider_kind: str  # e.g. "gitea", "github"
    host: str  # e.g. "git.example.org" or "github.com"
    owner: str | None = None  # optional org/user


@dataclass(frozen=True)
class TokenResult:
    """
    A resolved token plus metadata about its source.

    Attributes:
        token: the token itself.
        source: where it came from, as an error names it: the environment
            variable, "gh", the keyring entry or "prompt".
    """

    token: str
    source: str
