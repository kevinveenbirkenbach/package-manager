"""
Args:
    argv: the `pkgmgr` arguments, run with urllib's network handlers and
        webbrowser.open replaced so no request leaves the process.
    FAKE_GH_STATE: JSON file; its "https" entry maps "METHOD /path?query"
        below https://api.github.com to {"status", "headers", "body"}, and
        "https_per_token" maps the sha256 of an Authorization header to
        such routes, which win for that token; any other https request gets
        404.
    FAKE_HTTP_LOG: JSON-lines file receiving each request's URL, method,
        timeout, body and the sha256 of its Authorization header.
    FAKE_BROWSER_LOG: JSON-lines file receiving each URL webbrowser.open
        was asked to open.
"""

from __future__ import annotations

import email.message
import hashlib
import io
import json
import os
import runpy
import sys
import urllib.request
import urllib.response
import webbrowser
from pathlib import Path

API = "https://api.github.com"
NOT_FOUND = {"status": 404}


def _append(variable: str, entry: dict) -> None:
    with open(os.environ[variable], "a", encoding="utf-8") as log:
        log.write(json.dumps(entry) + "\n")


def _https_open(
    _handler: object, request: urllib.request.Request
) -> urllib.response.addinfourl:
    auth = hashlib.sha256(request.get_header("Authorization", "").encode()).hexdigest()
    data = request.data.decode() if isinstance(request.data, bytes) else None
    _append(
        "FAKE_HTTP_LOG",
        {
            "url": request.full_url,
            "method": request.get_method(),
            "timeout": request.timeout,
            "body": data,
            "authorization_sha256": auth,
        },
    )
    state = json.loads(Path(os.environ["FAKE_GH_STATE"]).read_text(encoding="utf-8"))
    route = f"{request.get_method()} {request.full_url.removeprefix(API)}"
    routes = {
        **state.get("https", {}),
        **state.get("https_per_token", {}).get(auth, {}),
    }
    try:
        answer = routes[route]
    except KeyError:
        answer = NOT_FOUND
    headers = email.message.Message()
    for key, value in answer.get("headers", {}).items():
        headers[key] = value
    body = json.dumps(answer.get("body", {})).encode()
    response = urllib.response.addinfourl(
        io.BytesIO(body), headers, request.full_url, answer["status"]
    )
    response.msg = "fake"
    return response


def _plain_http(_handler: object, request: urllib.request.Request) -> None:
    raise AssertionError(f"plain http opened: {request.full_url}")


def _browser(url: str, *_args: object, **_kwargs: object) -> bool:
    _append("FAKE_BROWSER_LOG", {"url": url})
    return True


def main() -> None:
    urllib.request.HTTPSHandler.https_open = _https_open
    urllib.request.HTTPHandler.http_open = _plain_http
    webbrowser.open = _browser
    sys.argv = ["pkgmgr", *sys.argv[1:]]
    runpy.run_module("pkgmgr", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
