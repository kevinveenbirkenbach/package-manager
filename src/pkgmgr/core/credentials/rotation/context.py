from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from .errors import RotationError
from .io import RotationIO
from .state import digest as keyed_digest

DEFAULT_GRACE_HOURS = 24.0


def _recorded_roots(refs: dict[str, Any]) -> list[str]:
    """
    Args:
        refs: the refs of a state entry; up to version 2.18 one held a single
            directory as "root".
    """
    single = refs.get("root")
    return [*refs.get("roots", ()), *([single] if single else ())]


def _is_root(root: str) -> bool:
    return os.path.isabs(root) and os.path.isdir(root)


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
        digest_key: the per-install key of every digest.
        started_at: when the pending rotation started, None without one.
        refs: non-secret references a handler keeps between start and
            complete, e.g. a key id or fingerprint. At a start over a
            pending rotation it already holds that rotation's old refs.
        digest: digest of the new value; a handler sets it at start as soon
            as the value is stored, so a later failure still leaves a
            pending rotation.
        superseded_refs: at a start over a pending rotation, all refs of that
            rotation, e.g. the new key it created, so the handler can withdraw
            what the abandoned start issued; empty otherwise and never stored.
    """

    io: RotationIO
    options: RotateOptions
    target: str | None
    digest_key: bytes = field(repr=False)
    started_at: datetime | None = None
    refs: dict[str, Any] = field(default_factory=dict)
    digest: str | None = None
    superseded_refs: dict[str, Any] = field(default_factory=dict)
    step_number: int = 0

    def fingerprint(self, value: str) -> str:
        """
        Returns:
            The keyed digest of value, see state.digest.
        """
        return keyed_digest(value, self.digest_key)

    def old_digests(self) -> set[str]:
        """
        Returns:
            Digests of the values this rotation replaces: the original old
            value and the new values of every start it superseded.
        """
        found = {
            self.refs.get("previous_digest"),
            *self.refs.get("superseded_digests", ()),
        }
        return {item for item in found if item}

    def step(self, title: str) -> None:
        self.step_number += 1
        self.io.say(f"\nStep {self.step_number}: {title}")

    def say(self, text: str) -> None:
        self.io.say(f"  {text}")

    @property
    def repos(self) -> tuple[str, ...]:
        """
        Returns:
            The repositories that hold the credential: the given ones, else
            the recorded ones, and at a start over a pending rotation also
            those that rotation gave its value to.
        """
        own = self.options.repos or self.refs.get("repos", ())
        return tuple(dict.fromkeys((*own, *self.superseded_refs.get("repos", ()))))

    @property
    def roots(self) -> tuple[str, ...]:
        """
        Returns:
            The absolute paths of the directories swept for env files: --root
            and every recorded one, also those of the replaced rotation. A
            recorded one that is gone is left out when --root names another.

        Raises:
            RotationError: there is no such directory, or the recorded path is
                relative, which another working directory reads differently.
        """
        roots = _recorded_roots(self.refs) + _recorded_roots(self.superseded_refs)
        if self.options.root:
            given = str(Path(self.options.root).expanduser().resolve())
            roots = [given, *filter(_is_root, roots)]
        roots = tuple(dict.fromkeys(roots))
        lost = next((root for root in roots if not _is_root(root)), None)
        if lost:
            raise RotationError(
                f"Cannot find the directory '{lost}'; pass --root with the one "
                "that holds the env files."
            )
        return roots
