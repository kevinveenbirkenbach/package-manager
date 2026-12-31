from __future__ import annotations

import re
import subprocess
from functools import cache

TIMEOUT_S = 10
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_HOSTNAME = re.compile(r"^hostname (\S+)$", re.MULTILINE)
_SETTINGS = ("ssh", "-G", "-o", "CanonicalizeHostname=no", "--")


@cache
def host_behind(name: str) -> str:
    """
    Args:
        name: the server that an ssh address names.

    Returns:
        The server that the ssh settings of the user give for it, which is another
        one for an alias. It is the name itself when ssh is missing or does not
        tell. ssh connects to nothing for that.
    """
    if not _NAME.fullmatch(name):
        return name
    try:
        told = subprocess.run(
            [*_SETTINGS, name],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return name
    found = _HOSTNAME.search(told.stdout)
    return found[1] if found and told.returncode == 0 else name
