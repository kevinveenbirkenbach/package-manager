from __future__ import annotations

import http.client
import urllib.parse
import urllib.request
from email.message import Message
from typing import IO

DEFAULT_PORTS = {"http": ":80", "https": ":443"}


def _server(url: str) -> tuple[str, str]:
    """
    Returns:
        The scheme and the lower-case host with its port, which is left out
        when it is the default one.
    """
    parts = urllib.parse.urlsplit(url)
    default_port = DEFAULT_PORTS.get(parts.scheme, "")
    return parts.scheme, parts.netloc.lower().removesuffix(default_port)


class _SameServerRedirect(urllib.request.HTTPRedirectHandler):
    """
    Args:
        url: the URL of the original request; every hop is compared with it.
    """

    max_redirections = 5
    max_repeats = 1

    def __init__(self, url: str) -> None:
        self._server = _server(url)

    def redirect_request(  # nocheck: clean.parameters -- urllib's own signature
        self,
        req: urllib.request.Request,
        fp: IO[bytes],
        code: int,
        msg: str,
        headers: Message,
        newurl: str,
    ) -> urllib.request.Request | None:
        """
        Returns:
            The request for newurl with the credential headers, or None for a
            write and for another server, so the redirect surfaces as its 3xx
            status.
        """
        if req.get_method() != "GET" or _server(newurl) != self._server:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def open_with_credential(
    request: urllib.request.Request, timeout: int
) -> http.client.HTTPResponse:
    """
    Args:
        request: a request with a credential in its headers or its URL.
        timeout: the seconds to wait for the server.

    Returns:
        The answer. A GET follows up to five redirects, each of them only to
        the scheme, host and port of the request.

    Raises:
        urllib.error.HTTPError: the server answered with an error or with a
            redirect that is not followed.
    """
    opener = urllib.request.build_opener(_SameServerRedirect(request.full_url))
    return opener.open(request, timeout=timeout)
