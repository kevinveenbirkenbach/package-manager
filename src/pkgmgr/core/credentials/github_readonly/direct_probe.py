from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from email.message import Message

from .tokens import well_formed

API = "https://api.github.com"
MALFORMED = "no well-formed token, not sent"
TIMEOUT_SECONDS = 20
USER_AGENT = "pkgmgr-github-readonly"
MAX_BODY = 1_000_000
DENIED = 403
MESSAGE_CHARS = 120


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args: object) -> None:
        """
        Returns:
            None, so urllib raises the redirect as an HTTPError instead of
            sending the token on to another URL.
        """


@dataclass(frozen=True)
class Answer:
    """
    Args:
        status: the HTTP status, 0 when no answer came.
        headers: the lower-cased headers of the answer, {} when none came.
        body: the parsed JSON body of the answer, {} when none parsed.
        error: the exception name when no answer came, else empty.
    """

    status: int
    headers: dict[str, str] = field(default_factory=dict)
    body: object = field(default_factory=dict)
    error: str = ""

    def message(self) -> str:
        """
        Returns:
            The "message" of a JSON error body, empty when there is none.
        """
        text = self.body.get("message") if isinstance(self.body, dict) else None
        return text.strip() if isinstance(text, str) else ""

    def describe(self) -> str:
        if self.error:
            return self.error
        message = self.message()[:MESSAGE_CHARS]
        return f"HTTP {self.status} ({message})" if message else f"HTTP {self.status}"


def _parse(raw: bytes) -> object:
    try:
        return json.loads(raw) if raw.strip() else {}
    except ValueError:
        return {}


def _lowered(headers: Message | None) -> dict[str, str]:
    return {key.lower(): value for key, value in (headers or Message()).items()}


def _error_answer(error: urllib.error.HTTPError) -> Answer:
    try:
        raw = error.read(MAX_BODY)
    except (OSError, http.client.HTTPException):
        raw = b""
    finally:
        error.close()
    return Answer(error.code, _lowered(error.headers), _parse(raw))


def request(token: str, method: str, path: str, body: bytes | None = None) -> Answer:
    """
    Args:
        token: the token, sent in the Authorization header only.
        method: the HTTP method.
        path: the API path below https://api.github.com.
        body: the request body, None for none.

    Returns:
        The answer of api.github.com, without gh and without following a
        redirect, so no gh login or keyring entry answers in the token's
        place.

    Raises:
        ValueError: when path does not start with a single "/", which could
            move the request, and the token with it, off api.github.com.
    """
    if not path.startswith("/") or path.startswith("//"):
        raise ValueError(f"API path must start with a single '/': {path!r}")
    if not well_formed(token):
        return Answer(0, error=MALFORMED)
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
    }
    if body is not None:
        headers["Content-Type"] = "application/json"
    sent = urllib.request.Request(API + path, data=body, headers=headers, method=method)
    opener = urllib.request.build_opener(NoRedirect)
    try:
        with opener.open(sent, timeout=TIMEOUT_SECONDS) as response:
            received = _lowered(response.headers)
            return Answer(response.status, received, _parse(response.read(MAX_BODY)))
    except urllib.error.HTTPError as error:
        return _error_answer(error)
    except (OSError, http.client.HTTPException, ValueError) as error:
        return Answer(0, error=type(error).__name__)
