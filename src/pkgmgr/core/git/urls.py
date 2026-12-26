from __future__ import annotations

import re
from urllib.parse import SplitResult, urlsplit

from ..text import visible

PUSH_SCHEMES = ("https", "ssh")
DEFAULT_PORTS = {"http": 80, "https": 443}
_UNCLEAR = re.compile(r"(?<=://)[^/\s]*[?#][^/\s]*@\S*")
_USERINFO = re.compile(r"(?<=://)(?!git@)[^/?#\s]*@")
_SCP_URL = re.compile(
    r"[A-Za-z0-9_][A-Za-z0-9._-]*@(?:[A-Za-z0-9][A-Za-z0-9.-]*|\[[0-9A-Fa-f:.]+\]):\S+"
)


def redact_urls(text: str) -> str:
    """
    Args:
        text: a diagnostic that may name remote URLs.

    Returns:
        The text with the userinfo of every scheme URL, which may carry a
        password or token, replaced by `***`; the plain user `git` stays. Of a
        URL with `?` or `#` before the `@` only the scheme stays: git ends the
        host at that character, so what follows the `@` would name another one.
    """
    return _USERINFO.sub("***@", _UNCLEAR.sub("***", text))


def is_address(text: str) -> bool:
    """
    Args:
        text: what a user typed for a repository.

    Returns:
        Whether it is an address and not a name or a folder.
    """
    return "://" in text or text.startswith("git@")


def shown(text: str) -> str:
    """
    Args:
        text: what a user typed for a repository, perhaps with a password.

    Returns:
        What a message may repeat of it: nothing up to the last `@`, nothing from
        a `?`, `#` or `;` on, and no control character.
    """
    return visible(re.split("[?#;]", text.rpartition("@")[2])[0])


def _scheme_url_allowed(url: str) -> bool:
    if url.split("://", 1)[0] not in PUSH_SCHEMES:
        return False
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
        user = parts.username or ""
    except ValueError:
        return False
    return bool(host) and not host.startswith("-") and not user.startswith("-")


def url_allowed(url: str) -> bool:
    """
    Args:
        url: a remote's address.

    Returns:
        Whether git reaches a server with it over https or ssh. Without a colon
        before the first slash, `git@host/path` is a folder on this computer.
    """
    if any(ch.isspace() or not ch.isprintable() for ch in url):
        return False
    if "://" not in url:
        return _SCP_URL.fullmatch(url) is not None
    return _scheme_url_allowed(url)


def is_git_remote_url(url: str) -> bool:
    """
    Args:
        url: an address of a mirror.

    Returns:
        Whether it may become a git remote: `git@host:owner/repo`, an ssh URL,
        or an http(s) URL that ends with `.git`. A page of PyPI is none, and
        neither is `git@host/path`, which git reads as a folder on this computer.
    """
    if url.startswith(("git@", "ssh://")):
        return url_allowed(url)
    return url.startswith(("https://", "http://")) and url.endswith(".git")


def _split(url: str) -> SplitResult:
    try:
        return urlsplit(url)
    except ValueError:
        return SplitResult("", "", "", "", "")


def _web_port(url: str) -> int | None:
    """
    Returns:
        The port of an http(s) URL that is not the default one of its scheme,
        None for every other URL.

    Raises:
        ValueError: The port is no number that a port can have.
    """
    parts = _split(url)
    if parts.scheme not in DEFAULT_PORTS or parts.port == DEFAULT_PORTS[parts.scheme]:
        return None
    return parts.port


def api_host(url: str) -> str:
    """
    Args:
        url: git URL of a repository.

    Returns:
        The lower-case host whose API manages it. A web port belongs to it, the
        port of an ssh URL does not; "" when the URL names no usable host.
    """
    host = parse_repo_from_git_url(url)[0].lower()
    if ":" in host:
        host = f"[{host}]"
    try:
        port = _web_port(url)
    except ValueError:
        return ""
    return f"{host}:{port}" if host and port else host


def _strip_dot_git(name: str) -> str:
    n = (name or "").strip()
    if n.lower().endswith(".git"):
        return n[:-4]
    return n


def _host_and_path(text: str) -> tuple[str, str]:
    if "://" in text:
        parsed = _split(text)
        return parsed.hostname or "", parsed.path
    if "@" in text and ":" in text:
        server = text.split("@", 1)[1]
        host, _, path = server.partition("]:" if server.startswith("[") else ":")
        return host.lstrip("["), path
    host, _, path = text.partition("/")
    return host, path


def same_repository(url: str, other: str) -> bool:
    """
    Args:
        url: git URL of a repository.
        other: another one.

    Returns:
        Whether both name the same path on the same host, whatever the protocol,
        the user and the port are.
    """
    (host, path), (other_host, other_path) = map(_host_and_path, (url, other))
    names = {_strip_dot_git(name.strip("/")) for name in (path, other_path)}
    return host.lower() == other_host.lower() and len(names) == 1


def parse_repo_from_git_url(url: str) -> tuple[str, str | None, str | None]:
    """
    Args:
        url: an ssh or http(s) URL, `git@host:owner/repo` or `host/owner/repo`,
            with or without `.git`.

    Returns:
        The host, the owner and the name of the repository; owner and name are
        None when the URL does not give both.
    """
    host, path = _host_and_path(url.strip())
    parts = [part for part in path.split("/") if part]
    if len(parts) < 2:
        return host.strip(), None, None
    return host.strip(), parts[0], _strip_dot_git(parts[1])
