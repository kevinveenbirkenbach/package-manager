from __future__ import annotations

import sys
from collections.abc import Callable

from pkgmgr.core.git.urls import api_repository, redact_urls
from pkgmgr.core.remote_provisioning import (
    RepoSpec,
    ensure_remote_repo,
    set_repo_visibility,
)
from pkgmgr.core.remote_provisioning.access import AccessOptions
from pkgmgr.core.remote_provisioning.types import EnsureResult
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
    repository = api_repository(url)
    if repository is None:
        print(
            f"[{label}] FAILED: {visible(redact_urls(url))} has to name a host, one "
            "owner and one repository, such as https://git.example.org/me/tool.git. "
            "Write a host with other letters than a to z in its 'xn--' form.",
            file=sys.stderr,
        )
        return False
    place = "/".join(repository)
    try:
        result = call(RepoSpec(*repository, private, description))
    except RuntimeError as exc:
        reason = visible(redact_urls(str(exc)))
        print(
            f"[{label}] FAILED: {place}: {reason}\n"
            f"[{label}] Fix that, then repeat the command.",
            file=sys.stderr,
        )
        return False
    advice = NOT_DONE.get(result.status)
    said = f"{result.status.upper()}: {place}: {result.message}{advice or ''}"
    print(f"[{label}] {said}")
    if result.url:
        print(f"[{label}] URL: {visible(result.url)}")
    return advice is None


def provision(*, url: str, private: bool, description: str, preview: bool) -> bool:
    """
    Args:
        url: the git URL of a repository, which is created if it does not exist.
        private: the visibility a new one gets.
        description: the description a new one gets.
        preview: change nothing.

    Returns:
        Whether it exists now; the outcome is printed.
    """
    options = AccessOptions(preview=preview)
    return _attempt(
        "REMOTE ENSURE",
        url,
        private,
        description,
        lambda spec: ensure_remote_repo(spec, options=options),
    )


def set_visibility(*, url: str, private: bool, description: str, preview: bool) -> bool:
    """
    Args:
        url: the git URL of a repository.
        private: the wanted visibility.
        description: its description.
        preview: change nothing.

    Returns:
        Whether it has that visibility now; the outcome is printed.
    """
    options = AccessOptions(preview=preview)
    return _attempt(
        "REMOTE VISIBILITY",
        url,
        private,
        description,
        lambda spec: set_repo_visibility(spec, private=private, options=options),
    )
