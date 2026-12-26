from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from importlib import resources


def shipped_key(key: str) -> str | None:
    """
    Args:
        key: The id of a public key.

    Returns:
        That key, armored, if pkgmgr brings it along: the key of its default
        repositories, and GitHub's, which older copies of that list pin.
    """
    file = resources.files("pkgmgr.config") / "keys" / f"{key}.asc"
    return file.read_text(encoding="ascii") if file.is_file() else None


@contextmanager
def keyring_with(key: str) -> Iterator[str | None]:
    """
    Args:
        key: The id of a public key.

    Returns:
        A context with a GnuPG directory that holds only this key and is deleted
        afterwards, so the user's keyring stays as it is. None if pkgmgr does not
        bring the key along or gpg cannot import it.
    """
    armored = shipped_key(key)
    if armored is None:
        yield None
        return
    with tempfile.TemporaryDirectory(prefix="pkgmgr-") as home:
        try:
            subprocess.run(
                ["gpg", "--homedir", home, "--batch", "--quiet", "--import"],
                input=armored,
                check=True,
                capture_output=True,
                text=True,
            )
        except (OSError, subprocess.CalledProcessError):
            yield None
            return
        yield home
