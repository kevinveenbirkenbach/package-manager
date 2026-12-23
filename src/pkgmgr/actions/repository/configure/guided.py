from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Step:
    """
    Attributes:
        name: Short name of the setting, such as "actions.policies"; the only
            part --check and --dry-run print.
        detail: What to set, with the exact declared value.
        url: The settings page of the step; only --apply prints it.
        verifiable: pkgmgr can read back whether the step is in place.
    """

    name: str
    detail: str
    url: str
    verifiable: bool

    def __str__(self) -> str:
        return self.name


def policies_step(slug: str, key: str, declared: Any) -> Step:
    """
    Args:
        slug: owner/name of the GitHub repository.
        key: The key below actions, such as "policies".
        declared: The declared value of that key.

    Returns:
        The step that sets actions.<key> in the repository settings.
    """
    value = json.dumps(declared, sort_keys=True, default=str)
    return Step(
        f"actions.{key}",
        f"set {slug} Actions {key} to {value}",
        f"https://github.com/{slug}/settings/actions",
        False,
    )


def app_step(slug: str, app: str, verifiable: bool) -> Step:
    """
    Args:
        slug: owner/name of the GitHub repository.
        app: Slug of the declared GitHub App.
        verifiable: The token can list what the App has access to.

    Returns:
        The step that gives the App access to the repository.
    """
    return Step(
        f"apps[{app}]",
        f"give the {app} App access to the repository {slug}",
        f"https://github.com/apps/{app}/installations/new",
        verifiable,
    )
