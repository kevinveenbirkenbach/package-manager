# src/pkgmgr/core/remote_provisioning/http/client.py
from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

from pkgmgr.core.credentials.opener import open_with_credential

from .errors import HttpError

ALLOWED_SCHEMES = frozenset({"http", "https"})


@dataclass(frozen=True)
class HttpResponse:
    status: int
    text: str
    json: dict[str, Any] | None = None


class HttpClient:
    """Tiny HTTP client (stdlib) with JSON support."""

    def __init__(self, timeout_s: int = 15) -> None:
        self._timeout_s = int(timeout_s)

    def request_json(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> HttpResponse:
        scheme = urllib.parse.urlsplit(url).scheme
        if scheme not in ALLOWED_SCHEMES:
            raise HttpError(
                status=0, message=f"unsupported URL scheme {scheme!r}", body=""
            )
        data: bytes | None = None
        final_headers: dict[str, str] = dict(headers or {})

        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            final_headers.setdefault("Content-Type", "application/json")

        req = urllib.request.Request(url=url, data=data, method=method.upper())
        for k, v in final_headers.items():
            req.add_header(k, v)
        return self._send(req)

    def _send(self, req: urllib.request.Request) -> HttpResponse:
        try:
            with open_with_credential(req, self._timeout_s) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return HttpResponse(
                    status=int(resp.status), text=raw, json=_json_object(raw)
                )
        except urllib.error.HTTPError as exc:
            raise _http_error(exc) from exc
        except (OSError, http.client.HTTPException) as exc:
            message = str(exc) or type(exc).__name__
            raise HttpError(status=0, message=message, body="") from exc
        except ValueError:
            raise HttpError(
                status=0,
                message="the URL or a header, such as the token, holds characters "
                "HTTP does not allow; check the token for line breaks",
            ) from None


def _http_error(exc: urllib.error.HTTPError) -> HttpError:
    """
    Returns:
        The error with the body of the answer. A redirect names the new
        address instead, without its query, which can hold a credential.
    """
    target = exc.headers.get("Location") if 300 <= exc.code < 400 else None
    if not target:
        return HttpError(int(exc.code), str(exc), _error_body(exc))
    address = urllib.parse.urljoin(exc.url, target).partition("?")[0]
    return HttpError(
        int(exc.code),
        f"{exc}; nothing was sent on to {address}, so update the repository URL",
    )


def _json_object(raw: str) -> dict[str, Any] | None:
    if not raw:
        return None
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return loaded if isinstance(loaded, dict) else None


def _error_body(exc: urllib.error.HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", errors="replace")
    except http.client.IncompleteRead as truncated:
        return truncated.partial.decode("utf-8", errors="replace")
    except (OSError, ValueError):
        return ""
