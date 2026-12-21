from __future__ import annotations

import hashlib
import re

FINE_GRAINED = "fine-grained PAT"
CLASSIC = "classic PAT"
KINDS = (("github_pat_", FINE_GRAINED), ("ghp_", CLASSIC))
PREFIXES = tuple(prefix for prefix, _ in KINDS)
SUPPORTED = tuple(name for _, name in KINDS)
UNKNOWN = "unknown type"
GITHUB_PREFIX = re.compile(r"^gh[a-z]_")
TOKEN_TEXT = re.compile(r"[A-Za-z0-9_]+")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def well_formed(token: str) -> bool:
    """
    Args:
        token: the text taken for a token.

    Returns:
        Whether it is one non-empty run of the letters, digits and
        underscores GitHub tokens consist of, so no whitespace or control
        character can reach an HTTP header.
    """
    return bool(TOKEN_TEXT.fullmatch(token))


def kind(token: str) -> str:
    return next((name for prefix, name in KINDS if token.startswith(prefix)), UNKNOWN)


def unsupported(token: str) -> str:
    """
    Args:
        token: a token of none of the supported kinds.

    Returns:
        The refusal line, naming the token's prefix kind but never the token.
    """
    match = GITHUB_PREFIX.match(token)
    prefix = match.group(0) if match else "no known prefix"
    return (
        f"unsupported token type ({prefix}): only a fine-grained (github_pat_) "
        "or classic (ghp_) personal access token can be proven read-only"
    )


def scope_verdict(token: str, headers: dict[str, str]) -> tuple[bool, str]:
    """
    Args:
        token: the classic token the headers were answered for.
        headers: the lower-cased response headers of an authenticated call.

    Returns:
        Whether the token's visible scopes are read-only, and the line
        saying so; any token but a classic one is refused.
    """
    if kind(token) != CLASSIC:
        return False, unsupported(token)
    if "x-oauth-scopes" in headers:
        scopes = [s.strip() for s in headers["x-oauth-scopes"].split(",")]
        writes = sorted(s for s in scopes if s and not s.startswith("read:"))
        found = f": write-capable {', '.join(writes)}" if writes else ""
        return not writes, f"classic token holds only read: scopes{found}"
    return False, (
        "classic token but GitHub reported no X-OAuth-Scopes: "
        "its write scopes stay unproven"
    )
