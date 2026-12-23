from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from pkgmgr.core.credentials.resolver import ResolutionOptions, TokenResolver
from pkgmgr.core.credentials.types import CredentialError
from pkgmgr.core.git.urls import parse_repo_from_git_url
from pkgmgr.core.remote_provisioning.http.client import HttpClient
from pkgmgr.core.remote_provisioning.http.errors import HttpError

GITHUB_HOST = "github.com"
GITHUB_API = "https://api.github.com"
PAGE_SIZE = 100
TIMEOUT_S = 10
BUDGET_S = 60


@dataclass
class ForgeFacts:
    """
    Pull-request and protection facts of every GitHub remote of one repository.

    Attributes:
        merged_heads: head SHA of a merged PR -> the branch it was merged
            into -> PR number.
        open_heads: head branch name of an open PR -> PR number.
        protected: branch names protected on any of the remotes.
        unavailable: why the facts could not be fetched, or None.
    """

    merged_heads: dict[str, dict[str, int]] = field(default_factory=dict)
    open_heads: dict[str, int] = field(default_factory=dict)
    protected: set[str] = field(default_factory=set)
    unavailable: str | None = None

    def add(self, other: ForgeFacts) -> None:
        for sha, merged in other.merged_heads.items():
            self.merged_heads.setdefault(sha, {}).update(merged)
        self.open_heads.update(other.open_heads)
        self.protected |= other.protected


ForgeSource = Callable[[dict[str, str]], ForgeFacts]


def github_slugs(remote_urls: dict[str, str]) -> list[tuple[str, str]]:
    slugs: list[tuple[str, str]] = []
    for url in remote_urls.values():
        host, owner, name = parse_repo_from_git_url(url)
        if (
            host.lower() == GITHUB_HOST
            and owner
            and name
            and (owner, name) not in slugs
        ):
            slugs.append((owner, name))
    return slugs


def _pages(
    http: HttpClient, headers: dict[str, str], url: str, deadline: float
) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        if time.monotonic() > deadline:
            raise HttpError(status=0, message=f"budget of {BUDGET_S}s exceeded")
        resp = http.request_json(
            "GET", f"{url}&per_page={PAGE_SIZE}&page={page}", headers=headers
        )
        batch = json.loads(resp.text or "[]")
        items.extend(batch)
        if len(batch) < PAGE_SIZE:
            return items
        page += 1


def fetch_forge_facts(remote_urls: dict[str, str]) -> ForgeFacts:
    facts = ForgeFacts()
    slugs = github_slugs(remote_urls)
    if not slugs:
        return facts

    try:
        token = (
            TokenResolver()
            .get_token(
                "github",
                GITHUB_HOST,
                options=ResolutionOptions(interactive=False, allow_prompt=False),
            )
            .token
        )
    except CredentialError as exc:
        facts.unavailable = f"no GitHub token ({exc})"
        return facts
    return facts_with_token(slugs, token)


def facts_with_token(slugs: list[tuple[str, str]], token: str) -> ForgeFacts:
    """
    Fetch the pull-request and protection facts of GitHub repositories.

    Args:
        slugs: (owner, name) of each repository.
        token: the GitHub token sent as bearer.

    Returns:
        The facts, or facts whose unavailable names the failing repository.
    """
    facts = ForgeFacts()
    http = HttpClient(timeout_s=TIMEOUT_S)
    deadline = time.monotonic() + BUDGET_S
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "pkgmgr",
    }
    for owner, name in slugs:
        base = f"{GITHUB_API}/repos/{owner}/{name}"
        try:
            for pr in _pages(http, headers, f"{base}/pulls?state=all", deadline):
                if pr["merged_at"]:
                    merged = facts.merged_heads.setdefault(pr["head"]["sha"], {})
                    merged[pr["base"]["ref"]] = pr["number"]
                elif pr["state"] == "open":
                    facts.open_heads[pr["head"]["ref"]] = pr["number"]
            for branch in _pages(
                http, headers, f"{base}/branches?protected=true", deadline
            ):
                facts.protected.add(branch["name"])
        except (HttpError, ValueError, KeyError, TypeError) as exc:
            return ForgeFacts(
                unavailable=f"GitHub API failed for {owner}/{name}: {exc}"
            )
    return facts
