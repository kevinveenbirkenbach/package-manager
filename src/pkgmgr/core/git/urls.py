from __future__ import annotations

import re
from urllib.parse import SplitResult, unquote, urlsplit

from ..text import visible

PUSH_SCHEMES = ("https", "ssh")
DEFAULT_PORTS = {"http": 80, "https": 443}
_WORD = re.compile(r"\S+")
_UNCLEAR = re.compile(r"(?<=://)[^/\s?#]*[?#](?=[^/\s]*@)\S*")
_USERINFO = re.compile(r"(?<=://)(?!git@[^@/?#\s]*(?:[/?#\s]|$))[^/?#\s]*@")
_NO_PORT = re.compile(r"(?<=://)[^/?#\s:@\[\]]*:(?!\d*(?:[/\s]|$))\S*/\S*@")
_KEYED = re.compile(
    r"((?:[?&;#]|%3F|%26)(?=[\w.-]*(?:=|%3D)[^&;#\s'\"])"
    r"[\w.-]*(?:token|secret|passw|key|auth)[\w.-]*(?:=|%3D))"
    r"[^&;#\s'\"]+",
    re.IGNORECASE,
)
_USER_AND_PASSWORD = re.compile(r"(?<!\S)[^\s:/@]+:[^\s/@]+@[^\s/]+/")
_AFTER_THE_NAME = re.compile(r"[?#;&=%]")
_ADDRESS_START = re.compile(r"(?<![^\s'\"])[^\s'\"]*?://")
_REST_OF_WORD = re.compile(r"[^\s'\"]*")
_ADDRESS_WORD = re.compile(r"(?<![^\s'\"])[^\s'\"]*(?:://|[@?#;&%])[^\s'\"]*")
_SCP_URL = re.compile(
    r"[A-Za-z0-9_][A-Za-z0-9._-]*@(?:[A-Za-z0-9][A-Za-z0-9.-]*|\[[0-9A-Fa-f:.]+\]):"
    r"(?!\S*@\[)\S+"
)
_SERVER = re.compile(
    r"(?:[A-Za-z0-9_][A-Za-z0-9._-]*|\[[0-9A-Fa-f:.]+(?:%25[A-Za-z0-9._-]+)?\])"
    r"(?::[0-9]*)?"
)
_API_HOST = re.compile(r"[a-z0-9][a-z0-9._-]*|[0-9a-f:.]+")
_API_NAME = re.compile(r"(?!\.{1,2}$)[A-Za-z0-9._-]+")


def _without_odd_password(word: re.Match[str]) -> str:
    """
    Args:
        word: characters without a space between them.

    Returns:
        The word, but only up to its scheme and `***` when what follows the first
        colon is no port and holds a `/` before the last `@`. That can be a
        password, or an address whose server git reads before the `/`.
    """
    before, at, _ = word[0].rpartition("@")
    clear = _NO_PORT.sub("***", before + at)
    return word[0] if clear == before + at else clear


def redact_urls(text: str) -> str:
    """
    Args:
        text: a diagnostic that may name remote URLs.

    Returns:
        The text with the userinfo of every scheme URL, which may carry a
        password or token, replaced by `***`; the plain user `git` stays. Of a
        URL with `?`, `#` or an odd port before the `@` only the scheme stays:
        git ends the host there, so what follows the `@` would name another one.
        The value of a key such as `access_token` in a query becomes `***` too.
    """
    clear = _WORD.sub(_without_odd_password, _UNCLEAR.sub("***", text))
    return _KEYED.sub(r"\1***", _USERINFO.sub("***@", clear))


def holds_password(text: str) -> bool:
    """
    Args:
        text: free text that may name an address.

    Returns:
        Whether one in it carries a password or a token, as far as that shows.
    """
    return redact_urls(text) != text or _USER_AND_PASSWORD.search(text) is not None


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
        What a message may repeat of it: nothing up to the last `@`, nothing that
        follows a name, such as `?key=value`, and no control character. When the
        `@` may belong to such a value, only `***` is left.
    """
    before, _, name = text.replace("%40", "@").rpartition("@")
    user = before.rpartition("://")[2]
    host = _AFTER_THE_NAME.split(user)[0]
    is_value = host != user and ("." in host or "/" not in name)
    if is_value or "/" in user or "=" in user:
        return "***"
    return visible(_AFTER_THE_NAME.split(name)[0])


def _as_one_address(message: str) -> str:
    """
    Returns:
        The message with all from its first address to its last `@` as shown
        gives it.
    """
    first = _ADDRESS_START.search(message)
    last = message.rfind("@")
    if first is None or last < first.end():
        return message
    end = last + len(_REST_OF_WORD.match(message, last)[0])
    start = first.start()
    return message[:start] + shown(message[start:end]) + message[end:]


def without_secrets(message: str) -> str:
    """
    Args:
        message: one line that may repeat what a user typed, perhaps an address
            with a password.

    Returns:
        It with each address as shown gives it, and no control character. A
        password may hold a space or a quote, so all from the first address to
        the last `@` counts as one, and what follows a name goes up to the end.
    """
    known = _as_one_address(message.replace("%40", "@"))
    before, scheme, address = known.partition("://")
    named = before + scheme + _AFTER_THE_NAME.split(address, maxsplit=1)[0]
    return visible(_ADDRESS_WORD.sub(lambda word: shown(word[0]), named))


def _one_server(parts: SplitResult) -> bool:
    """
    Returns:
        Whether git finds the server of a URL where Python finds it, and its name
        looks like no other one. Git decodes an ssh URL first, and takes what
        follows `@[` for the server, also behind the first slash.
    """
    user, _, server = parts.netloc.rpartition("@")
    if not _SERVER.fullmatch(server):
        return False
    if parts.scheme != "ssh":
        return True
    behind = unquote(f"{parts.path}?{parts.query}#{parts.fragment}")
    return "@[" not in behind and not set("/?#[]") & set(unquote(user))


def _scheme_url_allowed(url: str) -> bool:
    if url.split("://", 1)[0] not in PUSH_SCHEMES:
        return False
    try:
        parts = urlsplit(url)
        user = unquote(parts.username or "")
        plain = parts.port != 0 and url.split("/", 3)[2] == parts.netloc
    except ValueError:
        return False
    return plain and _one_server(parts) and user[:1] != "-"


def url_allowed(url: str) -> bool:
    """
    Args:
        url: a remote's address.

    Returns:
        Whether git reaches a server with it over https or ssh. Without a colon
        before the first slash, `git@host/path` is a folder on this computer. An
        address that git and Python, or a reader, can take for two different
        servers does not count. A server with other letters than a to z needs its
        `xn--` form.
    """
    if any(ch.isspace() or not ch.isprintable() for ch in url):
        return False
    if "://" not in url:
        return _SCP_URL.fullmatch(url) is not None
    return _scheme_url_allowed(url)


def looks_like_git_remote(url: str) -> bool:
    """
    Args:
        url: an address of a mirror.

    Returns:
        Whether it is meant as a git remote, also when is_git_remote_url refuses
        it. A page of PyPI is not.
    """
    is_web = url.startswith(("https://", "http://")) and url.endswith(".git")
    return is_web or url.startswith(("git@", "ssh://"))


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
    return looks_like_git_remote(url) and _one_server(_split(url))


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
        port of an ssh URL does not; "" when the URL names no usable host. One
        with other letters than a to z is none: Python and git can take it for
        two different servers, and only its `xn--` form is clear.
    """
    host = parse_repo_from_git_url(url)[0].lower()
    if not _API_HOST.fullmatch(host):
        return ""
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
    head, colon, _ = text.partition(":")
    if colon and ("@" in head or "/" not in head):
        server = text.split("@", 1)[1] if "@" in head else text
        host, _, path = server.partition("]:" if server.startswith("[") else ":")
        return host.lstrip("["), path
    host, _, path = text.partition("/")
    return host, path


def api_repository(url: str) -> tuple[str, str, str] | None:
    """
    Args:
        url: git URL of a repository.

    Returns:
        The host, the owner and the name its API knows it by. None when the host
        is not usable or the path is more or less than two plain names, because
        git could then reach another repository than the API changes.
    """
    host = api_host(url)
    parts = _host_and_path(url.strip())[1].strip("/").split("/")
    parts[-1] = _strip_dot_git(parts[-1])
    plain = len(parts) == 2 and all(map(_API_NAME.fullmatch, parts))
    if not host or not plain or "?" in url or "#" in url:
        return None
    return host, parts[0], parts[1]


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


def shown_in_full(url: str) -> bool:
    """
    Args:
        url: git URL of a repository.

    Returns:
        Whether redact_urls hides nothing of it but the login, and no step `.` or
        `..` after it leads to another repository than the one it seems to name.
        An ssh server gets what follows a `?` or `#` as part of the path.
    """
    login = _split(url).netloc.rpartition("@")[0]
    place = url.replace(f"{login}@", "", 1) if login else url
    steps = re.split("[/:?#]", unquote(place))
    hidden = redact_urls(url) not in (url, url.replace(f"{login}@", "***@", 1))
    return not hidden and not {".", ".."} & set(steps)


def parse_repo_from_git_url(url: str) -> tuple[str, str | None, str | None]:
    """
    Args:
        url: an ssh or http(s) URL, `git@host:owner/repo`, the same without the user
            or `host/owner/repo`, with or without `.git`.

    Returns:
        The host, the owner and the name of the repository; owner and name are
        None when the URL does not give both.
    """
    host, path = _host_and_path(url.strip())
    parts = [part for part in path.split("/") if part]
    if len(parts) < 2:
        return host.strip(), None, None
    return host.strip(), parts[0], _strip_dot_git(parts[1])
