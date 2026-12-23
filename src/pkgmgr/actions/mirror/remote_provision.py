from __future__ import annotations

import sys
from typing import Callable

from pkgmgr.core.git.urls import api_host, parse_repo_from_git_url, redact_urls
from pkgmgr.core.remote_provisioning import (
    RepoSpec,
    ensure_remote_repo,
    set_repo_visibility,
)
from pkgmgr.core.remote_provisioning.ensure import EnsureOptions
from pkgmgr.core.remote_provisioning.types import EnsureResult
from pkgmgr.core.remote_provisioning.visibility import VisibilityOptions
from pkgmgr.core.text import visible

NOT_DONE = {
    "failed": "",
    "notfound": " Create it with 'pkgmgr mirror provision'.",
}


def _attempt(
    label: str,
    url: str,
    private: bool,
    description: str,
    call: Callable[[RepoSpec], EnsureResult],
) -> bool:
    """
    Args:
        label: what is done, for the output.
        url: git URL of the remote repository.
        private: the wanted visibility.
        description: its description.
        call: does it through the provider's API.

    Returns:
        Whether it is done; a refusal is printed.
    """
    _, owner, name = parse_repo_from_git_url(url)
    host = api_host(url)
    if not host or not owner or not name:
        print(
            f"[{label}] FAILED: {redact_urls(url)} names no host, owner "
            "and repository.",
            file=sys.stderr,
        )
        return False
    try:
        result = call(RepoSpec(host, owner, name, private, description))
    except RuntimeError as exc:
        print(f"[{label}] FAILED: {visible(redact_urls(str(exc)))}", file=sys.stderr)
        return False
    advice = NOT_DONE.get(result.status)
    print(f"[{label}] {result.status.upper()}: {result.message}{advice or ''}")
    if result.url:
        print(f"[{label}] URL: {visible(result.url)}")
    return advice is None


def provision(*, url: str, private: bool, description: str, preview: bool) -> bool:
    """
    Create the repository behind url if it does not exist.

    Args:
        url: its git URL.
        private: the visibility a new one gets.
        description: the description a new one gets.
        preview: change nothing.

    Returns:
        Whether it exists now; the outcome is printed.
    """
    options = EnsureOptions(preview=preview)
    return _attempt(
        "REMOTE ENSURE",
        url,
        private,
        description,
        lambda spec: ensure_remote_repo(spec, options=options),
    )


def set_visibility(*, url: str, private: bool, description: str, preview: bool) -> bool:
    """
    Make the repository behind url private or public.

    Args:
        url: its git URL.
        private: the wanted visibility.
        description: its description.
        preview: change nothing.

    Returns:
        Whether it has that visibility now; the outcome is printed.
    """
    options = VisibilityOptions(preview=preview)
    return _attempt(
        "REMOTE VISIBILITY",
        url,
        private,
        description,
        lambda spec: set_repo_visibility(spec, private=private, options=options),
    )
