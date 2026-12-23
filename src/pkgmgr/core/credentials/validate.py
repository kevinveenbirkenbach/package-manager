from __future__ import annotations

import http.client
import json
import urllib.error
import urllib.request

from .opener import open_with_credential

GITHUB_KINDS = ("github", "github.com")
GITHUB_HOST = "github.com"
REJECTED = 401


def validate_token(provider_kind: str, host: str, token: str) -> bool | None:
    """
    Args:
        provider_kind: the provider; only GitHub tokens are checked.
        host: the provider's host; only github.com is asked.
        token: the token, sent in the Authorization header only.

    Returns:
        True for a token GitHub accepts, False for an empty one or one it
        rejects with a 401, None when the answer tells nothing: another
        provider or host, no network, a server error, a rate limit, a
        redirect to another server or a body that is no JSON.
    """
    if not token:
        return False
    address = host.strip().lower() or GITHUB_HOST
    if provider_kind.strip().lower() not in GITHUB_KINDS or address != GITHUB_HOST:
        return None

    req = urllib.request.Request(
        "https://api.github.com/user",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "pkgmgr",
        },
        method="GET",
    )
    try:
        with open_with_credential(req, timeout=10) as resp:
            json.loads(resp.read().decode("utf-8"))
            return True
    except urllib.error.HTTPError as exc:
        return False if exc.code == REJECTED else None
    except (OSError, http.client.HTTPException, ValueError):
        return None
