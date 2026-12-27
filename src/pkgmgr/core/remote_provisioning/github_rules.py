from __future__ import annotations

import json
from urllib.parse import quote

from .http.client import HttpClient

GITHUB_HOST = "github.com"
GITHUB_API = "https://api.github.com"
LEFT_OUT = ("always", "exempt")
HELD = ("never", "pull_requests_only")
PULL_REQUEST = "pull_request"


def api_headers(token: str | None) -> dict[str, str]:
    """
    Args:
        token: the GitHub token sent as bearer, None to ask without one.
    """
    plain = {"Accept": "application/vnd.github+json", "User-Agent": "pkgmgr"}
    return {"Authorization": f"Bearer {token}", **plain} if token else plain


def bypass_mode(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], number: int
) -> object:
    """
    Args:
        http: the client.
        headers: the headers with the token.
        slug: owner and name of the repository.
        number: a ruleset that holds there.

    Returns:
        What GitHub answers for the right of the user of the token to pass by the
        ruleset. Only a value of LEFT_OUT or HELD has a meaning.

    Raises:
        HttpError, ValueError, LookupError, TypeError, RecursionError: GitHub does
            not tell.
    """
    url = f"{GITHUB_API}/repos/{slug[0]}/{slug[1]}/rulesets/{number}"
    resp = http.request_json("GET", url, headers=headers)
    return json.loads(resp.text)["current_user_can_bypass"]


def pull_request_rulesets(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], branch: str
) -> list[object]:
    """
    Args:
        http: the client.
        headers: the headers, with a token when the repository is private.
        slug: owner and name of the repository.
        branch: one of its branches, or one that it does not have yet.

    Returns:
        What GitHub names as the number of each ruleset that takes changes of the
        branch only through a pull request.

    Raises:
        HttpError, ValueError, TypeError, RecursionError: GitHub does not tell.
    """
    base = f"{GITHUB_API}/repos/{slug[0]}/{slug[1]}/rules/branches"
    url = f"{base}/{quote(branch, safe='')}?per_page=100"
    rules = json.loads(http.request_json("GET", url, headers=headers).text)
    if not isinstance(rules, list):
        raise TypeError("no list of rules")
    known = (rule for rule in rules if isinstance(rule, dict))
    return [
        rule.get("ruleset_id") for rule in known if rule.get("type") == PULL_REQUEST
    ]
