from __future__ import annotations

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
    pull_request_rulesets,
)
from pkgmgr.core.remote_provisioning.http.client import HttpClient
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from pkgmgr.core.text import visible

TIMEOUT_S = 10
SILENT = ResolutionOptions(interactive=False, allow_prompt=False, quiet=True)


def _on_github(remote: str, cwd: str) -> list[tuple[str, str]]:
    """
    Returns:
        Owner and name of each repository on GitHub that a push to the remote reaches.
    """
    urls = try_git(cwd, "remote", "get-url", "--push", "--all", "--", remote) or ""
    named = filter(None, map(api_repository, urls.splitlines()))
    slugs = ((owner, name) for host, owner, name in named if host == GITHUB_HOST)
    return [*dict.fromkeys(slugs)]


def _with_token(owner: str) -> dict[str, str]:
    """
    Raises:
        CredentialError: pkgmgr finds no token for a repository of the owner.
    """
    found = TokenResolver().get_token("github", GITHUB_HOST, owner, SILENT)
    return api_headers(found.token)


def _rulesets(
    http: HttpClient, slug: tuple[str, str], branch: str
) -> tuple[dict[str, str], list[object]]:
    """
    Returns:
        The headers with the token, empty when nothing is left to ask, and the
        answer of pull_request_rulesets.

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
        return (_with_token(slug[0]) if rulesets else {}), rulesets
    headers = _with_token(slug[0])
    return headers, pull_request_rulesets(http, headers, slug, branch)


def _mode(
    http: HttpClient, headers: dict[str, str], slug: tuple[str, str], number: object
) -> object:
    if not isinstance(number, int):
        return None
    try:
        return bypass_mode(http, headers, slug, number)
    except (HttpError, ValueError, LookupError, TypeError, RecursionError):
        return None


def _is_closed(slug: tuple[str, str], branch: str) -> bool | None:
    """
    Args:
        slug: owner and name of a repository on GitHub.
        branch: one of its branches.

    Returns:
        Whether GitHub refuses a push of this user to the branch, because it takes
        changes only through a pull request. None when only a token shows that and
        none does; False when GitHub does not answer.
    """
    http = HttpClient(timeout_s=TIMEOUT_S)
    try:
        headers, rulesets = _rulesets(http, slug, branch)
    except CredentialError:
        return None
    except (HttpError, ValueError, TypeError, RecursionError):
        return False
    modes = [_mode(http, headers, slug, number) for number in rulesets]
    if any(mode in HELD for mode in modes):
        return True
    return False if all(mode in LEFT_OUT for mode in modes) else None


def refuse_closed_on_github(branch: str, remote: str, way: str, cwd: str) -> None:
    """
    Args:
        branch: the branch that a command is about to push.
        remote: where it goes.
        way: a sentence that names what works instead.
        cwd: any directory inside the repository.

    Raises:
        RuntimeError: a rule of GitHub takes changes of the branch only through a
            pull request, and this user has no right to bypass it.
    """
    for slug in _on_github(remote, cwd):
        closed = _is_closed(slug, branch)
        if closed:
            raise RuntimeError(
                f"{visible(branch)} takes changes only through a pull request, says "
                f"GitHub about {'/'.join(slug)}, and you may not bypass that. {way}"
            )
        if closed is None:
            print(
                f"[INFO] GitHub may refuse the push of {visible(branch)} to "
                f"{'/'.join(slug)}: no token shows whether you may go there without "
                "a pull request."
            )
