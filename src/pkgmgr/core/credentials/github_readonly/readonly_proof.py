from __future__ import annotations

from dataclasses import dataclass

from .direct_probe import API, request
from .paths import repo_owner
from .tokens import FINE_GRAINED, SUPPORTED, kind, scope_verdict, unsupported
from .write_probes import (
    INVALID_BODY,
    ORG_PROBES,
    PAT_DENIED,
    permission_denied,
    probes,
)

RATE_LIMIT = "/rate_limit"
PER_PAGE = 100
LIST_PAGES = 10
REASONS_SHOWN = 3
PUBLIC = (
    "it is public (or GitHub did not say it is private): a fine-grained token "
    "reads every public repository, also outside its grant, so a denied write "
    "there proves nothing; give a private repository"
)
NO_ADMIN = (
    "you are no admin of it (or GitHub did not say you are): the probes for "
    "Administration, Secrets, Webhooks, Environments and the alerts need the "
    "admin role, so a denial there could stem from your role, not the token"
)
ORGANIZATION = "Organization"
ACCOUNT_TYPES = (ORGANIZATION, "User")
PROBED = ", ".join(probe.name for probe in probes(organization=False))
ORG_PROBED = ", ".join(probe.name for probe in ORG_PROBES)


@dataclass(frozen=True)
class Proof:
    """
    Args:
        problem: why the token is not proven read-only, empty when it is.
        writable: the permissions whose write probe was not denied.
        repo: the repository the write probes ran against, empty for none.
        summary: the line saying what was proven.
    """

    problem: str = ""
    writable: tuple[str, ...] = ()
    repo: str = ""
    summary: str = ""


def owner_entries(token: str, owner: str) -> tuple[list[dict], str]:
    """
    Args:
        token: the token whose repositories GET /user/repos lists.
        owner: the lower-cased owner login.

    Returns:
        The listed repositories of owner in GitHub's full_name order, and
        why the listing failed (empty when it did not).
    """
    found: list[dict] = []
    for page in range(1, LIST_PAGES + 1):
        path = f"/user/repos?per_page={PER_PAGE}&page={page}&sort=full_name"
        answer = request(token, "GET", path)
        if answer.status != 200:
            return found, f"direct GET {API}/user/repos: {answer.describe()}"
        repos = answer.body if isinstance(answer.body, list) else []
        found += [
            repo
            for repo in repos
            if isinstance(repo, dict)
            and isinstance(repo.get("full_name"), str)
            and repo_owner(repo["full_name"]) == owner
        ]
        if len(repos) < PER_PAGE:
            break
    return found, ""


def listed_repo(token: str, owner: str) -> tuple[str, str]:
    """
    Args:
        token: the token whose repositories GET /user/repos lists.
        owner: the lower-cased owner login.

    Returns:
        The first repository of owner as OWNER/REPO (empty when none) and
        why none was found (empty when one was).
    """
    entries, problem = owner_entries(token, owner)
    if entries:
        return entries[0]["full_name"], ""
    if problem:
        return "", problem
    return "", f"the token lists no repository of {owner}"


def unproving(token: str, repo: str) -> str:
    """
    Args:
        token: the token to probe with.
        repo: the candidate probe repository as OWNER/REPO.

    Returns:
        Why a denied write on repo would say nothing about the token, empty
        when GET /repos/{repo} shows it under that name, private (so the
        token's read proves repo inside its grant), neither archived nor
        disabled, and the authenticated user administers it.
    """
    answer = request(token, "GET", f"/repos/{repo}")
    if answer.status != 200:
        return f"the token cannot read it: {answer.describe()}"
    body = answer.body if isinstance(answer.body, dict) else {}
    name = str(body.get("full_name") or repo)
    if name.lower() != repo.lower():
        return f"it is called {name} now, so give that name"
    return _unproving_facts(body)


def _unproving_facts(body: dict) -> str:
    """
    Args:
        body: what GET /repos/OWNER/REPO answered.

    Returns:
        Which of its facts keeps a denied write from proving anything,
        empty when none does.
    """
    if body.get("private") is not True:
        return PUBLIC
    if body.get("archived") is not False:
        return "it is archived (or GitHub did not say it is not)"
    if body.get("disabled") is not False:
        return "it is disabled (or GitHub did not say it is not)"
    rights = body.get("permissions")
    rights = rights if isinstance(rights, dict) else {}
    if rights.get("admin") is not True:
        return NO_ADMIN
    return ""


def proving_repo(token: str, owner: str, repos: list[str]) -> tuple[str, str]:
    """
    Args:
        token: the token to probe with.
        owner: the lower-cased owner login.
        repos: the OWNER/REPO names given by the operator.

    Returns:
        The repository of owner whose denied writes prove the token lacks
        the permission: the first given one, which must qualify, else the
        first listed one that qualifies; and why there is none (empty when
        there is one).
    """
    given = [repo for repo in repos if repo_owner(repo) == owner]
    if not given:
        return _listed_proving_repo(token, owner)
    reason = unproving(token, given[0])
    if reason:
        return "", f"the given probe repository {given[0]} proves nothing: {reason}"
    return given[0], ""


def _listed_proving_repo(token: str, owner: str) -> tuple[str, str]:
    entries, problem = owner_entries(token, owner)
    if problem:
        return "", problem
    reasons = []
    for entry in entries:
        name = entry["full_name"]
        if entry.get("private") is False:
            reasons.append(f"{name}: public")
            continue
        if entry.get("archived") is True or entry.get("disabled") is True:
            reasons.append(f"{name}: archived or disabled")
            continue
        reason = unproving(token, name)
        if not reason:
            return name, ""
        reasons.append(f"{name}: {reason}")
    if not reasons:
        reasons.append("the token lists none")
    return "", (
        f"no private repository of {owner} that you administer; cannot prove "
        f"the write permissions missing ({'; '.join(reasons[:REASONS_SHOWN])})"
    )


def is_organization(token: str, owner: str) -> tuple[bool, str]:
    """
    Args:
        token: the token to ask with.
        owner: the lower-cased owner login.

    Returns:
        Whether GET /users/{owner} names owner an organization, and why it
        named neither a user nor an organization (empty when it did).
    """
    answer = request(token, "GET", f"/users/{owner}")
    body = answer.body if answer.status == 200 else {}
    account = body.get("type") if isinstance(body, dict) else None
    if account not in ACCOUNT_TYPES:
        return False, (
            f"direct GET {API}/users/{owner} names {owner} neither a user nor an "
            f"organization: {answer.describe()}"
        )
    return account == ORGANIZATION, ""


def _fine_grained(token: str, owner: str, repos: list[str]) -> Proof:
    repo, problem = proving_repo(token, owner, repos)
    if problem:
        return Proof(problem=problem)
    organization, problem = is_organization(token, owner)
    if problem:
        return Proof(problem=problem, repo=repo)
    sent = probes(organization)
    writable = []
    for probe in sent:
        answer = request(token, probe.method, probe.path(repo), INVALID_BODY)
        if not permission_denied(answer, probe):
            writable.append(
                (probe.name, f"{probe.name} ({probe.method}: {answer.describe()})")
            )
    if writable:
        return Proof(
            problem=f"write not denied for lack of permission on {repo} "
            f"(only HTTP 403 '{PAT_DENIED}' proves it): "
            + ", ".join(text for _, text in writable),
            writable=tuple(name for name, _ in writable),
            repo=repo,
        )
    org = f", the organization {owner}" if organization else ""
    return Proof(
        repo=repo,
        summary="fine-grained token: proven to lack the probed write permissions "
        f"{', '.join(probe.name for probe in sent)} (HTTP 403 '{PAT_DENIED}', "
        f"probed on {repo}{org} and the account)",
    )


def readonly_proof(token: str, owner: str, repos: list[str]) -> Proof:
    """
    Args:
        token: the token to judge, sent by direct HTTPS only.
        owner: the lower-cased owner login whose repository a fine-grained
            token is probed against.
        repos: the OWNER/REPO names given by the operator.

    Returns:
        The proof: classic tokens by their X-OAuth-Scopes, fine-grained
        tokens by write requests whose body or target is invalid, so none
        can change anything even where the write is permitted; any other
        token type is refused unprobed.
    """
    if kind(token) not in SUPPORTED:
        return Proof(problem=unsupported(token))
    probe = f"direct GET {API}{RATE_LIMIT}"
    answer = request(token, "GET", RATE_LIMIT)
    if answer.status != 200:
        return Proof(problem=f"{probe}: {answer.describe()}")
    if kind(token) == FINE_GRAINED:
        return _fine_grained(token, owner, repos)
    ok, text = scope_verdict(token, answer.headers)
    return Proof(summary=text) if ok else Proof(problem=f"{probe}: {text}")
