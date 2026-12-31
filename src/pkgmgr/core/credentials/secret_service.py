from __future__ import annotations

from .store_keys import build_keyring_key
from .validate import GITHUB_HOST


class SecretServiceUnavailable(Exception):
    pass


def github_token(owner: str | None) -> str:
    """
    Args:
        owner: whose entry it is, None for the one that names no owner.

    Returns:
        The GitHub token of that entry.

    Raises:
        SecretServiceUnavailable: there is none, or it cannot be read.
    """
    try:
        import secretstorage
    except ImportError as exc:
        raise SecretServiceUnavailable("secretstorage not installed") from exc
    key = build_keyring_key("github", GITHUB_HOST, owner)
    try:
        connection = secretstorage.dbus_init()
        try:
            items = list(
                secretstorage.search_items(
                    connection, {"service": key.service, "username": key.username}
                )
            )
            unlocked = [item for item in items if not item.is_locked()]
            if not items:
                raise SecretServiceUnavailable("no GitHub token in the Secret Service")
            if not unlocked:
                raise SecretServiceUnavailable("Secret Service locked")
            return unlocked[0].get_secret().decode()
        finally:
            connection.close()
    except (secretstorage.exceptions.SecretStorageException, OSError) as exc:
        raise SecretServiceUnavailable(f"Secret Service unavailable: {exc}") from exc
