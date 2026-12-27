from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RepoParts:
    """
    Attributes:
        host: the server.
        port: the port of its ssh, None for the usual one.
        owner: the account.
        name: the repository.
        https: whether an https address named it.
    """

    host: str
    port: str | None
    owner: str
    name: str
    https: bool = False
