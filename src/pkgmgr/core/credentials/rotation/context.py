from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .io import RotationIO

DEFAULT_GRACE_HOURS = 24.0


@dataclass(frozen=True)
class RotateOptions:
    """
    Args:
        repos: OWNER/REPO list that receives GitHub secrets.
        root: directory swept for .env and custom.env files.
        key_path: path of the new SSH key.
        old_key: public key file of the SSH key being replaced.
        app_url: settings URL of the GitHub App whose key is rotated.
        inventory_file: YAML inventory file holding a provider credential.
        key: key of the provider credential in that file.
        grace_hours: hours the old credential stays valid before complete.
        force: start over a pending rotation, or complete before its deadline.
    """

    repos: tuple[str, ...] = ()
    root: str | None = None
    key_path: str | None = None
    old_key: str | None = None
    app_url: str | None = None
    inventory_file: str | None = None
    key: str | None = None
    grace_hours: float = DEFAULT_GRACE_HOURS
    force: bool = False


@dataclass
class RotationContext:
    """
    Args:
        io: every side effect goes through it.
        options: the command line options.
        target: the second positional, e.g. a secret name or LLM provider.
        started_at: when the pending rotation started, None without one.
        refs: non-secret references a handler keeps between start and
            complete, e.g. a key id or fingerprint.
        digest: digest of the new value recorded at start.
    """

    io: RotationIO
    options: RotateOptions
    target: str | None
    started_at: datetime | None = None
    refs: dict[str, Any] = field(default_factory=dict)
    digest: str | None = None
    step_number: int = 0

    def step(self, title: str) -> None:
        self.step_number += 1
        self.io.say(f"\nStep {self.step_number}: {title}")

    def say(self, text: str) -> None:
        self.io.say(f"  {text}")

    @property
    def repos(self) -> tuple[str, ...]:
        return self.options.repos or tuple(self.refs.get("repos", ()))

    @property
    def root(self) -> str | None:
        return self.options.root or self.refs.get("root")
