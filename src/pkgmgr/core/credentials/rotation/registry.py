from __future__ import annotations

from .errors import RotationError
from .handlers.base import Handler
from .handlers.claude import ClaudeHandler
from .handlers.docker import DockerHandler
from .handlers.github.cli import GhCliHandler
from .handlers.github.secret import GithubSecretHandler
from .handlers.gpg import GpgHandler
from .handlers.keyring.llm import LlmHandler
from .handlers.keyring.pkgmgr_token import PkgmgrTokenHandler
from .handlers.keyring.pypi import PypiHandler
from .handlers.provider_token import ProviderTokenHandler
from .handlers.ssh import SshHandler

HANDLERS: dict[str, Handler] = {
    handler.kind: handler
    for handler in (
        GhCliHandler(),
        GithubSecretHandler(),
        PypiHandler(),
        LlmHandler(),
        SshHandler(),
        GpgHandler(),
        DockerHandler(),
        ClaudeHandler(),
        PkgmgrTokenHandler(),
        ProviderTokenHandler(),
    )
}


def get_handler(name: str) -> Handler:
    handler = HANDLERS.get(name)
    if handler is None:
        raise RotationError(
            f"Unknown credential '{name}'; choose {', '.join(HANDLERS)}."
        )
    return handler


def credential_key(name: str, target: str | None) -> str:
    return f"{name}:{target}" if target else name
