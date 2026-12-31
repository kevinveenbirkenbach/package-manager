from __future__ import annotations

from enum import Enum, auto

from pkgmgr.actions.repository._trusted import try_git
from pkgmgr.core.credentials.resolver import ResolutionOptions, TokenResolver
from pkgmgr.core.credentials.types import CredentialError
from pkgmgr.core.git.urls import api_repository
from pkgmgr.core.remote_provisioning.github_rules import (
    GITHUB_HOST,
    HELD,
    LEFT_OUT,
    api_headers,
    bypass_mode,
    leads_to_github,
    pull_request_rulesets,
    pulls_into,
)
from pkgmgr.core.remote_provisioning.http.client import HttpClient
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from pkgmgr.core.text import visible

from .account import account_of, push_account

TIMEOUT_S = 10
SILENT = ResolutionOptions(interactive=False, allow_prompt=False, quiet=True)


class _Answer(Enum):
    """
    Attributes:
        OPEN: GitHub takes a push of the asked account to the branch.
        CLOSED: it refuses one, because the branch takes changes only through a
            pull request.
        HIDDEN: only a token shows that, and none does.
        MISSING: GitHub did not answer, or answered with an error.
    """

    OPEN = auto()
    CLOSED = auto()
    HIDDEN = auto()
    MISSING = auto()


def _on_github(remote: str, cwd: str) -> dict[tuple[str, str], list[str]]:
    """
    Returns:
        Owner and name of each repository on GitHub that a push to the remote
        reaches, with the addresses that lead there.
    """
    urls = try_git(cwd, "remote", "get-url", "--push", "--all", "--", remote) or ""
    found: dict[tuple[str, str], list[str]] = {}
    for url in urls.splitlines():
        named = api_repository(url)
        if named is not None and leads_to_github(url):
            found.setdefault(named[1:], []).append(url)
    return found


def _token_for(owner: str) -> str:
    """
    Raises:
        CredentialError: pkgmgr finds no token for a repository of the owner.
    """
    return TokenResolver().get_token("github", GITHUB_HOST, owner, SILENT).token


def _rulesets(
    http: HttpClient, slug: tuple[str, str], branch: str
) -> tuple[str, list[object]]:
    """
    Returns:
        The token, empty when nothing is left to ask, and the answer of
        pull_request_rulesets.

    Raises:
        CredentialError: only a token shows more, and there is none.
        HttpError, ValueError, TypeError, RecursionError: GitHub does not tell.
    """
    try:
        rulesets = pull_request_rulesets(http, api_headers(None), slug, branch)
    except HttpError as exc:
        if not exc.status:
            raise
    else:
        return (_token_for(slug[0]) if rulesets else ""), rulesets
    token = _token_for(slug[0])
    return token, pull_request_rulesets(http, api_headers(token), slug, branch)


def _mode(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], number: object
) -> object:
    if not isinstance(number, int):
        return None
    try:
        return bypass_mode(http, headers, slug, number)
    except (HttpError, ValueError, LookupError, TypeError, RecursionError):
        return None


def _asked(http: HttpClient, slug: tuple[str, str], branch: str) -> tuple[_Answer, str]:
    """
    Args:
        http: the client.
        slug: owner and name of a repository on GitHub.
        branch: one of its branches.

    Returns:
        The answer, and the token when it counts only for the account of it.
    """
    try:
        token, rulesets = _rulesets(http, slug, branch)
    except CredentialError:
        return _Answer.HIDDEN, ""
    except (HttpError, ValueError, TypeError, RecursionError):
        return _Answer.MISSING, ""
    headers = api_headers(token)
    modes = [_mode(http, headers, slug, number) for number in rulesets]
    if any(mode in HELD for mode in modes):
        return _Answer.CLOSED, token
    if all(mode in LEFT_OUT for mode in modes):
        return _Answer.OPEN, token if modes else ""
    return _Answer.HIDDEN, ""


def _accounts(
    http: HttpClient, token: str, urls: list[str], cwd: str
) -> tuple[str, str]:
    """
    Args:
        http: the client.
        token: the token that GitHub was asked with, or empty.
        urls: the addresses of one repository that the push goes to.
        cwd: any directory inside the checkout.

    Returns:
        The account of the token, and the accounts as which the push goes out when
        surely none of them is that one. Each is empty when nobody can tell.
    """
    asked = account_of(http, token) if token else ""
    if not asked:
        return "", ""
    pushing = {push_account(http, url, cwd) for url in urls}
    if {"", asked.casefold()} & {name.casefold() for name in pushing}:
        return asked, ""
    return asked, " and ".join(sorted(pushing))


def _why_not(
    answer: _Answer, branch: str, there: str, accounts: tuple[str, str]
) -> str:
    """
    Args:
        answer: what GitHub says.
        branch: the branch as a terminal may show it.
        there: owner and name of the repository.
        accounts: what _accounts gives.

    Returns:
        Why a command stops that has to be certain, or that may not push there.
    """
    asked, pushing = accounts
    if pushing:
        return (
            f"The push goes out as {pushing}, but GitHub was asked with a token of "
            f"{asked}, so nobody can tell whether {branch} of {there} takes it "
            "without a pull request, and nothing was changed. Give pkgmgr a token of "
            "the account that pushes."
        )
    if answer is _Answer.CLOSED:
        who = (
            f"{asked}, the account it answered for,"
            if asked
            else "the account it answered for"
        )
        return (
            f"{branch} takes changes only through a pull request, says GitHub about "
            f"{there}, and {who} may not bypass that."
        )
    return (
        f"GitHub does not tell whether {branch} of {there} takes changes without a "
        "pull request, so nothing was changed. Try it again later or with a token "
        f"that can read {there}."
    )


def refuse_closed_on_github(
    branch: str, remote: str, way: str, cwd: str, certain: bool = False
) -> None:
    """
    Args:
        branch: the branch that a command is about to push.
        remote: where it goes.
        way: a sentence that names what works instead.
        cwd: any directory inside the repository.
        certain: refuse as well when GitHub does not tell.

    Raises:
        RuntimeError: a rule of GitHub takes changes of the branch only through a
            pull request, and the account that pushes has no right to bypass it, as
            far as anybody can tell; or nobody can, and the command has to be
            certain.
    """
    http = HttpClient(timeout_s=TIMEOUT_S)
    shown = visible(branch)
    for slug, urls in _on_github(remote, cwd).items():
        answer, token = _asked(http, slug, branch)
        asked, pushing = _accounts(http, token, urls, cwd)
        there = "/".join(slug)
        is_closed = answer is _Answer.CLOSED and not pushing
        is_unclear = answer is not _Answer.OPEN or bool(pushing)
        if is_closed or (certain and is_unclear):
            raise RuntimeError(
                f"{_why_not(answer, shown, there, (asked, pushing))} {way}"
            )
        if pushing:
            right = "may" if answer is _Answer.OPEN else "may not"
            print(
                f"[INFO] {shown} of {there} takes changes only through a pull "
                f"request. GitHub says that {asked} {right} bypass that, but the push "
                f"goes out as {pushing}, so it decides only at the push."
            )
        if answer is _Answer.HIDDEN:
            print(
                f"[INFO] GitHub may refuse the push of {shown} to {there}: no token "
                "shows whether you may go there without a pull request."
            )


def warn_of_pulls(branch: str, remote: str, cwd: str) -> None:
    """
    Name the open pull requests on GitHub that go into a branch.

    Args:
        branch: a branch that is about to be deleted on the remote.
        remote: the remote. When GitHub does not tell for one of its repositories,
            that is said instead.
        cwd: any directory inside the repository.
    """
    http = HttpClient(timeout_s=TIMEOUT_S)
    shown = visible(branch)
    for slug in _on_github(remote, cwd):
        there = "/".join(slug)
        try:
            token = _token_for(slug[0])
        except CredentialError:
            token = None
        try:
            numbers = pulls_into(http, api_headers(token), slug, branch)
        except (HttpError, ValueError, LookupError, TypeError, RecursionError):
            print(
                f"[WARN] GitHub does not tell whether open pull requests of {there} "
                f"go into {shown}. It can close one when the branch is deleted."
            )
            continue
        if numbers:
            named = ", ".join(f"{there}#{number}" for number in numbers)
            print(
                f"[WARN] Open pull requests go into {shown}: {named}. GitHub can "
                "close them when the branch is deleted."
            )
