from __future__ import annotations

import re
from urllib.parse import urlparse

from pkgmgr.core.git.urls import redact_urls
from pkgmgr.core.text import visible

from .model import RepoParts

_NAME_RE = re.compile(r"^[a-z0-9_-]+$")
_PART = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
_PORT = re.compile(r"[0-9]{1,5}")


def _checked(parts: RepoParts) -> RepoParts:
    """
    Args:
        parts: what an address names. It becomes a folder, an address for git
            and text on the terminal.

    Returns:
        The same parts.

    Raises:
        ValueError: one of them would leave the folder, look like an option or
            not print as it is.
    """
    _ensure_valid_repo_name(parts.name)
    if not _PART.fullmatch(parts.host) or not _PART.fullmatch(parts.owner):
        raise ValueError(
            "Host and owner must start with a letter or digit and hold only "
            "letters, digits, '.', '-' and '_'."
        )
    if parts.port is not None and not _PORT.fullmatch(parts.port):
        raise ValueError("The port must be a number.")
    return parts


def parse_identifier(identifier: str) -> RepoParts:
    ident = identifier.strip()

    if "://" in ident or ident.startswith("git@"):
        return _parse_git_url(ident)

    parts = ident.split("/")
    if len(parts) != 3:
        raise ValueError("Identifier must be URL or 'provider(:port)/owner/repo'.")

    host_with_port, owner, name = parts
    host, port = _split_host_port(host_with_port)

    return _checked(RepoParts(host=host, port=port, owner=owner, name=name))


def _parse_git_url(url: str) -> RepoParts:
    if url.startswith("git@") and "://" not in url:
        left, right = url.split(":", 1)
        host = left.split("@", 1)[1]
        owner, name = right.lstrip("/").split("/", 1)
        name = _strip_git_suffix(name)
        return _checked(RepoParts(host=host, port=None, owner=owner, name=name))

    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = str(parsed.port) if parsed.port else None
    path = (parsed.path or "").strip("/")

    if not host or "/" not in path:
        raise ValueError(f"Could not parse git URL: {visible(redact_urls(url))}")

    owner, name = path.split("/", 1)
    name = _strip_git_suffix(name)

    return _checked(RepoParts(host=host, port=port, owner=owner, name=name))


def _split_host_port(host: str) -> tuple[str, str | None]:
    if ":" in host:
        h, p = host.split(":", 1)
        return h, p or None
    return host, None


def _strip_git_suffix(name: str) -> str:
    return name.removesuffix(".git")


def _ensure_valid_repo_name(name: str) -> None:
    if not _NAME_RE.fullmatch(name):
        raise ValueError("Repository name must match: lowercase a-z, 0-9, '_' and '-'.")
