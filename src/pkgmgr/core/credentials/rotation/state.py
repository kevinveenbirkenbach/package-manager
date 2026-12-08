from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import tempfile
from pathlib import Path
from typing import Any

from .errors import RotationError

STATE_VERSION = 1
DIGEST_CHARS = 12
DIGEST_KEY_NAME = "digest.key"
DIGEST_KEY_BYTES = 32


def digest(value: str, key: bytes) -> str:
    """
    Args:
        value: a credential value; it stays in memory and is never stored.
        key: the per-install key from StateStore.digest_key.

    Returns:
        "hmac-sha256:" plus the first hex characters of the value's
        HMAC-SHA256 under key. Every value, high-entropy token or
        operator-chosen password alike, gets this keyed digest, so a printed
        or stored digest is no offline dictionary oracle without the key.
    """
    mac = hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()
    return "hmac-sha256:" + mac[:DIGEST_CHARS]


def default_state_path() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return Path(base) / "pkgmgr" / "credentials.json"


class StateStore:
    """
    Args:
        path: the JSON file holding names, timestamps, digests and grace
            deadlines of every rotation; it never holds a credential value.
            Its directory also holds the digest key.
    """

    def __init__(self, path: Path) -> None:
        self.path = path

    def load(self) -> dict[str, dict[str, Any]]:
        if not self.path.is_file():
            return {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise RotationError(f"Cannot read the state file {self.path}.") from exc
        credentials = data.get("credentials", {}) if isinstance(data, dict) else {}
        return credentials if isinstance(credentials, dict) else {}

    def get(self, key: str) -> dict[str, Any]:
        return dict(self.load().get(key, {}))

    def digest_key(self) -> bytes:
        """
        Returns:
            The random per-install HMAC key kept beside the state file with
            mode 0600, created on first use.

        Raises:
            RotationError: the key file is unreadable or not a key.
        """
        path = self.path.parent / DIGEST_KEY_NAME
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            try:
                key = path.read_bytes()
            except OSError as exc:
                raise RotationError(f"Cannot read the digest key {path}.") from exc
            if len(key) != DIGEST_KEY_BYTES:
                raise RotationError(f"{path} holds no digest key.")
            return key
        key = secrets.token_bytes(DIGEST_KEY_BYTES)
        with os.fdopen(fd, "wb") as handle:
            handle.write(key)
        return key

    def put(self, key: str, entry: dict[str, Any]) -> None:
        credentials = self.load()
        credentials[key] = entry
        self._write({"version": STATE_VERSION, "credentials": credentials})

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".credentials-")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
                handle.write("\n")
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
