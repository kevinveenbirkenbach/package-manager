from __future__ import annotations

import json
from urllib.parse import quote

from pkgmgr.core.git.ssh_host import host_behind
from pkgmgr.core.git.urls import parse_repo_from_git_url

from .http.client import HttpClient
from .http.errors import HttpError

GITHUB_HOST = "github.com"
GITHUB_HOSTS = {GITHUB_HOST, f"ssh.{GITHUB_HOST}", f"www.{GITHUB_HOST}"}
GITHUB_API = "https://api.github.com"
LEFT_OUT = ("always", "exempt")
HELD = ("never", "pull_requests_only")
PULL_REQUEST = "pull_request"
PAGE_SIZE = 100
MOST_PAGES = 50
NOT_FOUND = 404


def leads_to_github(url: str) -> bool:
    """
    Args:
        url: git URL of a repository.

    Returns:
        Whether its server is GitHub, also as an alias in the ssh settings of the
        user.
    """
    host = parse_repo_from_git_url(url)[0]
    if host.lower() in GITHUB_HOSTS:
        return True
    by_ssh = url.strip().startswith("ssh://") or "://" not in url
    return by_ssh and host_behind(host).lower() in GITHUB_HOSTS


def api_headers(token: str | None) -> dict[str, str]:
    """
    Args:
        token: the GitHub token sent as bearer, None to ask without one.
    """
    plain = {"Accept": "application/vnd.github+json", "User-Agent": "pkgmgr"}
    return {"Authorization": f"Bearer {token}", **plain} if token else plain


def failure_of(slug: tuple[str, str], error: Exception) -> str:
    """
    Args:
        slug: owner and name of the repository.
        error: why GitHub told nothing about it.

    Returns:
        The words for that, with the way on when GitHub shows no such repository.
    """
    name = "/".join(slug)
    failed = f"GitHub API failed for {name}: {error}"
    if not isinstance(error, HttpError) or error.status != NOT_FOUND:
        return failed
    return (
        f"{failed}. When {name} is gone, take its remote out with 'git remote remove'; "
        "when it is private, the token of its owner has no access to it"
    )


def user_login(http: HttpClient, headers: dict[str, str]) -> str:
    """
    Args:
        http: the client.
        headers: the headers with the token.

    Returns:
        The name of the account that the token belongs to.

    Raises:
        HttpError, ValueError, LookupError, TypeError, RecursionError: GitHub does
            not tell.
    """
    resp = http.request_json("GET", f"{GITHUB_API}/user", headers=headers)
    login = json.loads(resp.text)["login"]
    if not isinstance(login, str):
        raise TypeError("no login")
    return login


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


def _rules_of(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], branch: str
) -> list[object]:
    """
    Returns:
        The rules of the branch from all pages.

    Raises:
        HttpError, ValueError, TypeError, RecursionError: GitHub does not tell, or
            it names full pages without an end.
    """
    base = f"{GITHUB_API}/repos/{slug[0]}/{slug[1]}/rules/branches"
    url = f"{base}/{quote(branch, safe='')}?per_page={PAGE_SIZE}"
    rules: list[object] = []
    for number in range(1, MOST_PAGES + 1):
        page = url if number == 1 else f"{url}&page={number}"
        batch = json.loads(http.request_json("GET", page, headers=headers).text)
        if not isinstance(batch, list):
            raise TypeError("no list of rules")
        rules.extend(batch)
        if len(batch) < PAGE_SIZE:
            return rules
    raise ValueError("rules without an end")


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
        HttpError, ValueError, TypeError, RecursionError: as _rules_of raises them.
    """
    rules = _rules_of(http, headers, slug, branch)
    known = (rule for rule in rules if isinstance(rule, dict))
    return [
        rule.get("ruleset_id") for rule in known if rule.get("type") == PULL_REQUEST
    ]


def pulls_into(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], branch: str
) -> list[int]:
    """
    Args:
        http: the client.
        headers: the headers, with a token when the repository is private.
        slug: owner and name of the repository.
        branch: one of its branches.

    Returns:
        The numbers of the open pull requests that go into the branch, 100 at most.

    Raises:
        HttpError, ValueError, LookupError, TypeError, RecursionError: GitHub does
            not tell.
    """
    base = f"{GITHUB_API}/repos/{slug[0]}/{slug[1]}/pulls?state=open"
    url = f"{base}&base={quote(branch, safe='')}&per_page=100"
    pulls = json.loads(http.request_json("GET", url, headers=headers).text)
    if not isinstance(pulls, list):
        raise TypeError("no list of pull requests")
    return [int(pull["number"]) for pull in pulls]
