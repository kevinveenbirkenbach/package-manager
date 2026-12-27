from __future__ import annotations

import re
from dataclasses import replace
from urllib.parse import SplitResult, urlsplit

from pkgmgr.core.git.urls import PUSH_SCHEMES, is_address

from .model import RepoParts

_NAME_RE = re.compile(r"^[a-z0-9_-]+$")
_HOST = re.compile(r"[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9_-])?")
_PART = re.compile(r"(?!-|\.+\Z|\.git\Z)[A-Za-z0-9._-]+", re.ASCII | re.IGNORECASE)
_PORT = re.compile(r"[0-9]{1,5}")
_FORMS = (
    "Write https://github.com/alice/mytool, git@github.com:alice/mytool.git or "
    "github.com/alice/mytool."
)


def _checked(parts: RepoParts) -> RepoParts:
    """
    Args:
        parts: what an address names. It becomes a folder, an address for git
            and text on the terminal.

    Returns:
        The same parts, the host in lower case.

    Raises:
        ValueError: one of them would leave the folder, look like an option or
            not print as it is, or lay a git directory where none belongs.
    """
    if not _HOST.fullmatch(parts.host):
        raise ValueError(
            "The server must start with a letter or digit, hold only letters, "
            "digits, '.', '-' and '_', and not end with '.'."
        )
    if not _PART.fullmatch(parts.owner) or not _PART.fullmatch(parts.name):
        raise ValueError(
            "Account and repository must hold only letters, digits, '.', '-' and "
            "'_', must not start with '-' and must be neither only dots nor '.git'."
        )
    if parts.port is not None and not (
        _PORT.fullmatch(parts.port) and 0 < int(parts.port) < 65536
    ):
        raise ValueError("The port must be a number from 1 to 65535.")
    return replace(parts, host=parts.host.lower())


def _named(host: str, port: str | None, path: str, https: bool = False) -> RepoParts:
    names = path.split("/")
    if len(names) != 2:
        raise ValueError(
            f"An address names a server, one account and one repository. {_FORMS}"
        )
    name = _strip_git_suffix(names[1])
    return _checked(
        RepoParts(host=host, port=port, owner=names[0], name=name, https=https)
    )


def parse_identifier(identifier: str) -> RepoParts:
    """
    Args:
        identifier: an https or ssh address, `git@host:account/name` or
            `host(:port)/account/name`, each with or without `.git`.

    Returns:
        The repository it names.

    Raises:
        ValueError: it is refused. The text gives the reason and repeats
            nothing of it.
    """
    if any(char.isspace() or not char.isprintable() for char in identifier):
        raise ValueError("An address holds no space and no control character.")
    if is_address(identifier):
        return _parse_git_url(identifier)
    server, _, path = identifier.partition("/")
    host, port = _split_host_port(server)
    return _named(host, port, path)


def _split(url: str) -> tuple[SplitResult, str | None]:
    """
    Args:
        url: an address with a scheme.

    Returns:
        Its parts and its port.

    Raises:
        ValueError: it is more than a server, a port and a path over https or
            SSH. The text repeats nothing of it.
    """
    try:
        parsed = urlsplit(url)
        port = None if parsed.port is None else str(parsed.port)
    except ValueError:
        raise ValueError("Its server or its port cannot be read.") from None
    if parsed.scheme not in PUSH_SCHEMES:
        raise ValueError(f"Only https and SSH are taken. {_FORMS}")
    if parsed.password is not None or parsed.username not in (None, "git"):
        raise ValueError(
            "It must hold no password, no token and no user name other than git."
        )
    if "?" in url or "#" in url:
        raise ValueError("It must end with the repository, without '?' and '#'.")
    return parsed, port


def _parse_git_url(url: str) -> RepoParts:
    if "://" not in url:
        server, _, path = url.removeprefix("git@").partition(":")
        return _named(server, None, path.lstrip("/"))

    parsed, port = _split(url)
    https = parsed.scheme == "https"
    if https and port:
        raise ValueError(
            "An https address with a port of its own is not supported. Use the SSH "
            "address."
        )
    return _named(parsed.hostname or "", port, parsed.path.strip("/"), https)


def _split_host_port(host: str) -> tuple[str, str | None]:
    if ":" in host:
        h, p = host.split(":", 1)
        return h, p or None
    return host, None


def _strip_git_suffix(name: str) -> str:
    return name[:-4] if name.lower().endswith(".git") else name


def ensure_valid_repo_name(name: str) -> None:
    """
    Args:
        name: the name that a new repository shall get.

    Raises:
        ValueError: it holds something else than lowercase letters, digits,
            `_` and `-`.
    """
    if not _NAME_RE.fullmatch(name):
        raise ValueError("Repository name must match: lowercase a-z, 0-9, '_' and '-'.")
