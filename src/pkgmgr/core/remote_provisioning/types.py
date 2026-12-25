from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

EnsureStatus = Literal[
    "exists",
    "created",
    "updated",
    "noop",
    "notfound",
    "skipped",
    "failed",
]


@dataclass(frozen=True)
class RepoSpec:
    host: str
    owner: str
    name: str
    private: bool = True
    description: str = ""
    default_branch: str | None = None


@dataclass(frozen=True)
class EnsureResult:
    status: EnsureStatus
    message: str
    url: str | None = None


class RemoteProvisioningError(RuntimeError):
    pass


class AuthError(RemoteProvisioningError):
    pass


class PermissionError(RemoteProvisioningError):
    pass


class NotFoundError(RemoteProvisioningError):
    pass


class PolicyError(RemoteProvisioningError):
    pass


class NetworkError(RemoteProvisioningError):
    pass


class UnsupportedProviderError(RemoteProvisioningError):
    pass
