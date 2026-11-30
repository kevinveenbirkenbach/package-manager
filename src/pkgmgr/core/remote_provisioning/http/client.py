# src/pkgmgr/core/remote_provisioning/http/client.py
from __future__ import annotations

import http.client
import json
import ssl
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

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
            with urllib.request.urlopen(
                req,
                timeout=self._timeout_s,
                context=ssl.create_default_context(),
            ) as resp:
                raw = resp.read().decode("utf-8", errors="replace")
                return HttpResponse(
                    status=int(resp.status), text=raw, json=_json_object(raw)
                )
        except urllib.error.HTTPError as exc:
            raise HttpError(
                status=int(exc.code), message=str(exc), body=_error_body(exc)
            ) from exc
        except (OSError, http.client.HTTPException) as exc:
            message = str(exc) or type(exc).__name__
            raise HttpError(status=0, message=message, body="") from exc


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
