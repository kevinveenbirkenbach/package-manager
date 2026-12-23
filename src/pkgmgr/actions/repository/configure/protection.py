from __future__ import annotations

from typing import Any

_ACTORS = {"users": [str], "teams": [str], "apps": [str]}
_TOGGLES = {
    "required_linear_history": bool,
    "allow_force_pushes": bool,
    "allow_deletions": bool,
    "block_creations": bool,
    "required_conversation_resolution": bool,
    "lock_branch": bool,
    "allow_fork_syncing": bool,
}
_REVIEW_RULES = {
    "dismiss_stale_reviews": bool,
    "require_code_owner_reviews": bool,
    "required_approving_review_count": int,
    "require_last_push_approval": bool,
}
_REVIEW_ACTORS = {
    "dismissal_restrictions": _ACTORS,
    "bypass_pull_request_allowances": _ACTORS,
}
_SWITCHED_OFF: dict[str, dict[str, list[str]]] = {
    "dismissal_restrictions": {},
    "bypass_pull_request_allowances": {"users": [], "teams": [], "apps": []},
}
_ACTOR_NAMES = {"users": "login", "teams": "slug", "apps": "slug"}
_ANY_APP = -1

PROTECTION_KEYS = (
    "required_status_checks",
    "enforce_admins",
    "required_pull_request_reviews",
    "restrictions",
)
PROTECTION_NULLABLE = frozenset({*PROTECTION_KEYS, "allow_force_pushes"})
PROTECTION_SHAPE: dict[str, Any] = {
    "required_status_checks": {
        "strict": bool,
        "contexts": [str],
        "checks": [{"context": str, "app_id": int}],
    },
    "enforce_admins": bool,
    "required_pull_request_reviews": {**_REVIEW_RULES, **_REVIEW_ACTORS},
    "restrictions": _ACTORS,
    **_TOGGLES,
}


def protection_body(declared: dict[str, Any], live: dict[str, Any]) -> dict[str, Any]:
    """
    Args:
        declared: The declared protection of one branch, holding every one of
            PROTECTION_KEYS.
        live: The protection GitHub returned for it, or an empty mapping when
            the branch has none.

    Returns:
        The request body that replaces the live protection: every declared
        value, and each live setting the declaration does not name, which
        GitHub resets when the body leaves it out. Required checks go as
        checks with their App, or as an empty contexts list, never as both,
        which GitHub refuses with HTTP 422.
    """
    kept = {key: True for key in _TOGGLES if key in live and live[key]["enabled"]}
    parts = {
        key: merge(declared[key], live.get(key) or {})
        for key, merge in _PARTS.items()
        if declared[key] is not None
    }
    return {**kept, **declared, **parts}


def answered(declared: dict[str, Any] | None) -> dict[str, Any] | None:
    """
    Args:
        declared: The declared protection of one branch, or None for none.

    Returns:
        The declaration in the words of GitHub's answer once it is in place, so
        that it compares equal: a toggle declared as null answers false, an
        empty dismissal or bypass mapping is absent, a bypass mapping that
        names nobody asks for nothing, and a check any App may set has no App.
    """
    if declared is None:
        return None
    parts = {
        key: False if value is None and PROTECTION_SHAPE[key] is bool else value
        for key, value in declared.items()
    }
    for key, answer in _ANSWERS.items():
        if parts.get(key):
            parts[key] = answer(parts[key])
    return parts


def _answered_checks(declared: dict) -> dict:
    if "checks" not in declared:
        return declared
    checks = [
        {**entry, "app_id": None} if entry.get("app_id") == _ANY_APP else entry
        for entry in declared["checks"]
    ]
    return {**declared, "checks": checks}


def _answered_reviews(declared: dict) -> dict:
    answer = {
        key: None if key in _SWITCHED_OFF and value == {} else value
        for key, value in declared.items()
    }
    bypass = answer.get("bypass_pull_request_allowances")
    if bypass and not any(bypass.values()):
        del answer["bypass_pull_request_allowances"]
    return answer


def _status_checks(declared: dict, live: dict) -> dict:
    checks = {entry["context"]: _bound(entry) for entry in live.get("checks", [])}
    for context in declared.get("contexts", []):
        checks.setdefault(context, {"context": context})
    for entry in declared.get("checks", []):
        known = checks.get(entry["context"], {})
        checks[entry["context"]] = {**known, **entry}
    sent = {"checks": list(checks.values())} if checks else {"contexts": []}
    return {"strict": declared["strict"], **sent}


def _bound(entry: dict) -> dict:
    app = _ANY_APP if entry["app_id"] is None else entry["app_id"]
    return {"context": entry["context"], "app_id": app}


def _reviews(declared: dict, live: dict) -> dict:
    body = {
        key: part[key]
        for part in (live, declared)
        for key in _REVIEW_RULES
        if key in part
    }
    for key in _REVIEW_ACTORS:
        actors = _review_actors(key, declared, live)
        if actors is not None:
            body[key] = actors
    return body


def _review_actors(key: str, declared: dict, live: dict) -> dict | None:
    if declared.get(key) == {}:
        return _SWITCHED_OFF[key] if key in live else None
    if key in declared or key in live:
        return _actors(declared.get(key, {}), live.get(key, {}))
    return None


def _restrictions(declared: dict, live: dict) -> dict:
    return {"users": [], "teams": [], **_actors(declared, live)}


def _actors(declared: dict, live: dict) -> dict:
    body = {}
    for kind, name in _ACTOR_NAMES.items():
        if kind in declared or kind in live:
            present = [entry[name] for entry in live.get(kind, [])]
            known = {each.lower() for each in present}
            wanted = declared.get(kind, [])
            body[kind] = present + [e for e in wanted if e.lower() not in known]
    return body


_PARTS = {
    "required_status_checks": _status_checks,
    "required_pull_request_reviews": _reviews,
    "restrictions": _restrictions,
}
_ANSWERS = {
    "required_status_checks": _answered_checks,
    "required_pull_request_reviews": _answered_reviews,
}
