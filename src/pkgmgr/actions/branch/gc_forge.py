from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field

from pkgmgr.actions.branch.default_ref import ALWAYS_PROTECTED
from pkgmgr.core.credentials.resolver import ResolutionOptions, TokenResolver
from pkgmgr.core.credentials.types import CredentialError
from pkgmgr.core.git.urls import parse_repo_from_git_url
from pkgmgr.core.remote_provisioning.github_rules import (
    GITHUB_API,
    GITHUB_HOST,
    LEFT_OUT,
    api_headers,
    bypass_mode,
    failure_of,
    leads_to_github,
)
from pkgmgr.core.remote_provisioning.http.client import HttpClient
from pkgmgr.core.remote_provisioning.http.errors import HttpError

PAGE_SIZE = 100
TIMEOUT_S = 10
BUDGET_S = 60
ALL_BRANCHES = "~ALL"
RULES_QUERY = """query($owner: String!, $name: String!, $after: String) {
  repository(owner: $owner, name: $name) {
    refs(refPrefix: "refs/heads/", first: 100, after: $after) {
      pageInfo { hasNextPage endCursor }
      nodes {
        name
        branchProtectionRule { id }
        refUpdateRule { pattern }
        rules(first: 100) {
          pageInfo { hasNextPage }
          nodes {
            repositoryRuleset {
              databaseId
              conditions { refName { include } }
            }
          }
        }
      }
    }
  }
}"""


@dataclass
class ForgeFacts:
    """
    Pull-request and protection facts of every GitHub remote of one repository.

    Attributes:
        merged_heads: head SHA of a merged PR -> the branch it was merged
            into -> PR number; only for the repositories in names.
        open_heads: head branch name of an open PR -> PR number.
        open_bases: branch name that an open PR goes into -> PR number. When it is
            deleted, GitHub can close that PR.
        protected: branch names protected on any of the remotes. A rule for
            all branches that leaves the user of the token out protects none.
        unavailable: why the facts could not be fetched, or None.
        unanswered: whether GitHub was asked, and did not answer or answered
            with an error.
        names: the repository of the first remote and those it is a fork of,
            in lower case; empty before the first facts are added.
        elsewhere: head SHA of a PR merged in any other repository -> the
            branch it was merged into -> that repository and the PR number.
    """

    merged_heads: dict[str, dict[str, int]] = field(default_factory=dict)
    open_heads: dict[str, int] = field(default_factory=dict)
    open_bases: dict[str, int] = field(default_factory=dict)
    protected: set[str] = field(default_factory=set)
    unavailable: str | None = None
    unanswered: bool = False
    names: list[str] = field(default_factory=list)
    elsewhere: dict[str, dict[str, str]] = field(default_factory=dict)

    def add(self, other: ForgeFacts) -> None:
        related = not self.names or {*other.names[:1]} <= {*self.names}
        self.names = self.names or other.names
        for sha, merged in other.merged_heads.items():
            if related:
                self.merged_heads.setdefault(sha, {}).update(merged)
                continue
            named = {base: f"{other.names[0]}#{merged[base]}" for base in merged}
            self.elsewhere.setdefault(sha, {}).update(named)
        for sha, named in other.elsewhere.items():
            self.elsewhere.setdefault(sha, {}).update(named)
        self.open_heads.update(other.open_heads)
        self.open_bases.update(other.open_bases)
        self.protected |= other.protected
        self.unavailable = self.unavailable or other.unavailable
        self.unanswered |= other.unanswered

    def unrelated(self, tips: list[str], bases: set[str]) -> str:
        """
        Args:
            tips: commits without evidence of a merge.
            bases: the branches a pull request has to be merged into.

        Returns:
            What to add to the reason they are kept for; empty without a pull
            request of them that was merged elsewhere.
        """
        named = [
            pull
            for sha in tips
            for base, pull in self.elsewhere.get(sha, {}).items()
            if base in bases
        ]
        if not named:
            return ""
        return (
            f"; {named[0]} is merged, but origin is no known fork of that "
            "repository, so only branch purge deletes it"
        )


ForgeSource = Callable[[dict[str, str]], ForgeFacts]


def first_facts(remote_urls: dict[str, str]) -> ForgeFacts:
    """
    Args:
        remote_urls: remote name -> URL, origin first.

    Returns:
        Empty facts to add those of the remotes to. When the first remote is
        not on GitHub, no repository there is related to it.
    """
    first = dict([*remote_urls.items()][:1])
    return ForgeFacts(names=[] if github_slugs(first) else [""])


def github_slugs(remote_urls: dict[str, str]) -> list[tuple[str, str]]:
    slugs: list[tuple[str, str]] = []
    for url in remote_urls.values():
        _, owner, name = parse_repo_from_git_url(url)
        if owner and name and (owner, name) not in slugs and leads_to_github(url):
            slugs.append((owner, name))
    return slugs


def _check_budget(deadline: float) -> None:
    if time.monotonic() > deadline:
        raise HttpError(status=0, message=f"budget of {BUDGET_S}s exceeded")


def _pages(
    http: HttpClient, headers: dict[str, str], url: str, deadline: float
) -> list[dict]:
    items: list[dict] = []
    page = 1
    while True:
        _check_budget(deadline)
        resp = http.request_json(
            "GET", f"{url}&per_page={PAGE_SIZE}&page={page}", headers=headers
        )
        batch = json.loads(resp.text)
        if not isinstance(batch, list):
            raise TypeError("no list in the answer")
        items.extend(batch)
        if len(batch) < PAGE_SIZE:
            return items
        page += 1


def _sources(node: dict, withheld: bool) -> list[dict | None]:
    """
    Args:
        node: a branch of the answer to RULES_QUERY.
        withheld: whether GitHub refused a part of it. It refuses the
            branchProtectionRule of a protected branch to all but admins.

    Returns:
        The ruleset behind every rule that holds for the branch. None stands
        for a classic protection, a ruleset the token cannot see and all that
        the answer leaves out.
    """
    rules = node["rules"]
    classic = node["branchProtectionRule"] or node["refUpdateRule"]
    unknown = withheld or classic or rules["pageInfo"]["hasNextPage"]
    sources = [rule["repositoryRuleset"] for rule in rules["nodes"]]
    return [*sources, None] if unknown else sources


def _rulesets(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], deadline: float
) -> dict[str, list[dict | None]]:
    """
    Args:
        http: the client.
        headers: the headers with the token.
        slug: owner and name of the repository.
        deadline: when the budget ends.

    Returns:
        Each branch with what _sources returns for it.
    """
    found: dict[str, list[dict | None]] = {}
    variables = {"owner": slug[0], "name": slug[1], "after": None}
    while True:
        _check_budget(deadline)
        resp = http.request_json(
            "POST",
            f"{GITHUB_API}/graphql",
            headers=headers,
            payload={"query": RULES_QUERY, "variables": variables},
        )
        answer = json.loads(resp.text)
        refs = answer["data"]["repository"]["refs"]
        withheld = {error["path"][3] for error in answer.get("errors", [])}
        for index, node in enumerate(refs["nodes"]):
            found[node["name"]] = _sources(node, index in withheld)
        if not refs["pageInfo"]["hasNextPage"]:
            return found
        variables["after"] = refs["pageInfo"]["endCursor"]


def _general(found: dict[str, list[dict | None]]) -> set[int]:
    """
    Args:
        found: the answer of _rulesets.

    Returns:
        The numbers of the rulesets for ALL_BRANCHES.
    """
    return {
        ruleset["databaseId"]
        for rulesets in found.values()
        for ruleset in filter(None, rulesets)
        if ALL_BRANCHES in ruleset["conditions"]["refName"]["include"]
    }


def _left_open(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], deadline: float
) -> set[str]:
    """
    Args:
        http: the client.
        headers: the headers with the token.
        slug: owner and name of the repository.
        deadline: when the budget ends.

    Returns:
        The branches held only by rules for ALL_BRANCHES that leave the user of
        the token out; none when GitHub does not tell.
    """
    try:
        found = _rulesets(http, headers, slug, deadline)
        passed = set()
        for number in _general(found):
            _check_budget(deadline)
            if bypass_mode(http, headers, slug, number) in LEFT_OUT:
                passed.add(number)
        return {
            name
            for name, rulesets in found.items()
            if rulesets and all(r and r["databaseId"] in passed for r in rulesets)
        }
    except (HttpError, ValueError, LookupError, TypeError):
        return set()


def _owner_tokens(slugs: list[tuple[str, str]]) -> dict[str, str]:
    """
    Args:
        slugs: (owner, name) of each repository.

    Returns:
        Each owner with the token for the repositories of this owner.

    Raises:
        CredentialError: pkgmgr finds no token for one of them.
    """
    resolver = TokenResolver()
    silent = ResolutionOptions(interactive=False, allow_prompt=False)
    return {
        owner: resolver.get_token("github", GITHUB_HOST, owner, silent).token
        for owner in dict.fromkeys(owner for owner, _name in slugs)
    }


def fetch_forge_facts(remote_urls: dict[str, str]) -> ForgeFacts:
    """
    Args:
        remote_urls: remote name -> URL, origin first.

    Returns:
        The facts of every repository on GitHub among them, or facts whose
        unavailable says why there are none.
    """
    facts = first_facts(remote_urls)
    slugs = github_slugs(remote_urls)
    if not slugs:
        return facts

    try:
        tokens = _owner_tokens(slugs)
    except CredentialError as exc:
        facts.unavailable = f"no GitHub token ({exc})"
        return facts
    facts.add(_facts(slugs, tokens))
    return facts


def _names(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], deadline: float
) -> list[str]:
    """
    Args:
        http: the client.
        headers: the headers with the token.
        slug: owner and name of the repository.
        deadline: when the budget ends.

    Returns:
        The name GitHub has for it, then those of the repositories it is a
        fork of; only the slug when GitHub does not tell.
    """
    url = f"{GITHUB_API}/repos/{slug[0]}/{slug[1]}"
    try:
        _check_budget(deadline)
        answer = json.loads(http.request_json("GET", url, headers=headers).text)
        found = [answer, answer.get("parent"), answer.get("source")]
        return [each["full_name"].lower() for each in found if each]
    except (HttpError, ValueError, KeyError, TypeError, AttributeError):
        return [f"{slug[0]}/{slug[1]}".lower()]


def _repository_facts(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], deadline: float
) -> ForgeFacts:
    """
    Args:
        http: the client.
        headers: the headers with the token.
        slug: owner and name of the repository.
        deadline: when the budget ends.

    Returns:
        The facts of this repository alone.
    """
    facts = ForgeFacts()
    base = f"{GITHUB_API}/repos/{slug[0]}/{slug[1]}"
    for pr in _pages(http, headers, f"{base}/pulls?state=all", deadline):
        if pr["merged_at"]:
            merged = facts.merged_heads.setdefault(pr["head"]["sha"], {})
            merged[pr["base"]["ref"]] = pr["number"]
        elif pr["state"] == "open":
            facts.open_heads[pr["head"]["ref"]] = pr["number"]
            facts.open_bases[pr["base"]["ref"]] = pr["number"]
    branches = _pages(http, headers, f"{base}/branches?protected=true", deadline)
    facts.protected = {branch["name"] for branch in branches}
    if facts.protected.difference(ALWAYS_PROTECTED):
        facts.protected -= _left_open(http, headers, slug, deadline)
    facts.names = _names(http, headers, slug, deadline)
    return facts


def _facts(slugs: list[tuple[str, str]], tokens: dict[str, str]) -> ForgeFacts:
    """
    Args:
        slugs: (owner, name) of each repository. The merges of a later one
            count only when the first one is a fork of it.
        tokens: each owner with the token sent as bearer for its repositories.

    Returns:
        The facts, or facts whose unavailable names the failing repository.
    """
    facts = ForgeFacts()
    http = HttpClient(timeout_s=TIMEOUT_S)
    deadline = time.monotonic() + BUDGET_S
    for owner, name in slugs:
        headers = api_headers(tokens[owner])
        try:
            facts.add(_repository_facts(http, headers, (owner, name), deadline))
        except (HttpError, ValueError, KeyError, TypeError) as exc:
            why = failure_of((owner, name), exc)
            return ForgeFacts(unavailable=why, unanswered=True)
    return facts


def facts_with_token(slugs: list[tuple[str, str]], token: str) -> ForgeFacts:
    """
    Args:
        slugs: (owner, name) of each repository, as _facts takes them.
        token: the GitHub token sent as bearer for all of them.

    Returns:
        As _facts returns them.
    """
    return _facts(slugs, {owner: token for owner, _name in slugs})
