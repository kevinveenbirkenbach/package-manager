from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from .check import (
    environment_reviewers,
    environment_rules,
    repository,
    section_report,
)
from .guided import Step
from .live import LiveError, Unreadable, gh_get, gh_list
from .secrets import Rotation, SecretWrite, secret_writes

PROTECTION_KEYS = (
    "required_status_checks",
    "enforce_admins",
    "required_pull_request_reviews",
    "restrictions",
)
WORKFLOW_KEYS = frozenset(
    {"default_workflow_permissions", "can_approve_pull_request_reviews"}
)
_REVIEWER_LOOKUP = {"User": ("users", "login"), "Team": ("orgs/{owner}/teams", "slug")}


@dataclass(frozen=True)
class Call:
    """
    Attributes:
        method: HTTP method of the write.
        path: REST path below api.github.com.
        body: JSON body, or None for a request without one.
    """

    method: str
    path: str
    body: Any

    def __str__(self) -> str:
        return f"{self.method} {self.path}"


@dataclass
class Plan:
    """
    Attributes:
        calls: The writes that make the live repository match, in order.
        secrets: The secrets to send after the calls, in order.
        skipped: One line per declared part no write is planned for, and why.
        guided: The settings no API can write that are not in place yet.
    """

    calls: list[Call] = field(default_factory=list)
    secrets: list[SecretWrite] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    guided: list[Step] = field(default_factory=list)

    def skip(self, line: str) -> None:
        if line not in self.skipped:
            self.skipped.append(line)


def plan(declaration: dict[str, Any], slug: str, rotation: Rotation) -> Plan:
    """
    Args:
        declaration: The merged declaration that load() returned.
        slug: owner/name of the GitHub repository to write to.
        rotation: Which secrets that exist by name to send again.

    Returns:
        The writes for every part --check reports as drift, none for a part
        that matches, and every missing or rotated secret; only GET
        requests are made.

    Raises:
        LiveError: The repository cannot be read, a declared reviewer
            does not exist, or more than one secret would read stdin.
    """
    repo = repository(slug)
    result = Plan()
    for section, planner in _PLANNERS.items():
        if section not in declaration:
            continue
        try:
            planner(result, slug, repo, declaration[section])
        except Unreadable:
            result.skip(f"{section}: the token may not read it")
    try:
        result.secrets = secret_writes(declaration, slug, rotation)
    except Unreadable:
        result.skip("secrets: the token may not read them")
    return result


def _drifts(result: Plan, section: str, slug: str, repo: dict, declared: Any) -> bool:
    report = section_report(section, slug, repo, declared)
    for line in report.unverified:
        result.skip(line)
    result.guided += report.guided
    return bool(report.drift)


def _changed(result: Plan, section: str, slug: str, repo: dict, declared: dict) -> dict:
    return {
        key: value
        for key, value in declared.items()
        if _drifts(result, section, slug, repo, {key: value})
    }


def _repository(result: Plan, slug: str, repo: dict, declared: dict) -> None:
    changed = _changed(result, "repository", slug, repo, declared)
    topics = changed.pop("topics", None)
    if changed:
        result.calls.append(Call("PATCH", f"repos/{slug}", changed))
    if topics is not None:
        live = repo["topics"]
        body = {"names": live + [name for name in topics if name not in live]}
        result.calls.append(Call("PUT", f"repos/{slug}/topics", body))


def _security(result: Plan, slug: str, repo: dict, declared: dict) -> None:
    changed = _changed(result, "security", slug, repo, declared)
    if changed:
        body = {"security_and_analysis": changed}
        result.calls.append(Call("PATCH", f"repos/{slug}", body))


def _branches(result: Plan, slug: str, repo: dict, declared: list) -> None:
    for item in declared:
        if "protection" not in item or not _drifts(
            result, "branches", slug, repo, [item]
        ):
            continue
        name = repo["default_branch"] if item.get("default") else item["name"]
        path = f"repos/{slug}/branches/{quote(name, safe='')}/protection"
        protection = item["protection"]
        if protection is None:
            result.calls.append(Call("DELETE", path, None))
            continue
        missing = [key for key in PROTECTION_KEYS if key not in protection]
        if missing:
            raise LiveError(
                f"branches[{name}].protection: --apply needs {', '.join(missing)}"
                "; null turns one off"
            )
        result.calls.append(Call("PUT", path, protection))


def _environments(result: Plan, slug: str, repo: dict, declared: list) -> None:
    for item in declared:
        name = item["name"]
        path = f"repos/{slug}/environments/{quote(name, safe='')}"
        rules = {k: v for k, v in item.items() if k not in ("secrets", "variables")}
        live_environment = gh_get(path)
        exists = live_environment is not None
        if not exists or _drifts(result, "environments", slug, repo, [rules]):
            body = _environment_body(slug, rules, live_environment or {})
            result.calls.append(Call("PUT", path, body))
        if "variables" in item:
            where = f"environments[{name}].variables"
            live = _live_variables(f"{path}/variables") if exists else {}
            _variables(result, where, f"{path}/variables", item["variables"], live)


def _environment_body(slug: str, rules: dict, live: dict) -> dict:
    body = _live_environment_body(live)
    body.update({k: v for k, v in rules.items() if k not in ("name", "reviewers")})
    if "reviewers" in rules:
        for entry in rules["reviewers"]:
            wanted = _reviewer(slug, entry)
            if wanted not in body["reviewers"]:
                body["reviewers"].append(wanted)
    return body


def _live_environment_body(live: dict) -> dict:
    body: dict[str, Any] = {
        "reviewers": [
            {"type": entry["type"], "id": entry["reviewer"]["id"]}
            for entry in environment_reviewers(live)
        ]
    }
    timer = environment_rules(live).get("wait_timer")
    if timer is not None:
        body["wait_timer"] = timer["wait_timer"]
    if "deployment_branch_policy" in live:
        body["deployment_branch_policy"] = live["deployment_branch_policy"]
    return body


def _reviewer(slug: str, entry: Any) -> dict:
    if isinstance(entry, str):
        entry = {"type": "User", "login": entry}
    kind = entry.get("type")
    if kind not in _REVIEWER_LOOKUP:
        raise LiveError(f"reviewer {entry!r}: type must be User or Team")
    if "id" in entry:
        return {"type": kind, "id": entry["id"]}
    prefix, key = _REVIEWER_LOOKUP[kind]
    if key not in entry:
        raise LiveError(f"reviewer {entry!r}: needs an id or a {key}")
    prefix = prefix.format(owner=slug.split("/", 1)[0])
    found = gh_get(f"{prefix}/{quote(entry[key], safe='')}")
    if found is None:
        raise LiveError(f"reviewer {entry[key]!r}: no such {kind.lower()}")
    return {"type": kind, "id": found["id"]}


def _labels(result: Plan, slug: str, repo: dict, declared: list) -> None:
    live = {
        label["name"].lower(): label["name"]
        for label in gh_list(f"repos/{slug}/labels", None)
    }
    for item in declared:
        body = dict(item)
        if "color" in body:
            body["color"] = body["color"].lstrip("#").lower()
        name = live.get(item["name"].lower())
        if name is None:
            result.calls.append(Call("POST", f"repos/{slug}/labels", body))
        elif _drifts(result, "labels", slug, repo, [item]):
            path = f"repos/{slug}/labels/{quote(name, safe='')}"
            del body["name"]
            result.calls.append(Call("PATCH", path, body))


def _actions(result: Plan, slug: str, repo: dict, declared: dict) -> None:
    for key, value in declared.items():
        if key == "permissions":
            _permissions(result, slug, repo, value)
        else:
            _drifts(result, "actions", slug, repo, {key: value})


def _permissions(result: Plan, slug: str, repo: dict, declared: dict) -> None:
    path = f"repos/{slug}/actions/permissions"
    general = {k: v for k, v in declared.items() if k not in WORKFLOW_KEYS}
    workflow = {k: v for k, v in declared.items() if k in WORKFLOW_KEYS}
    if general and _drifts(result, "actions", slug, repo, {"permissions": general}):
        if "enabled" not in general:
            general = {"enabled": _live_enabled(path), **general}
        result.calls.append(Call("PUT", path, general))
    if workflow and _drifts(result, "actions", slug, repo, {"permissions": workflow}):
        result.calls.append(Call("PUT", f"{path}/workflow", workflow))


def _live_enabled(path: str) -> bool:
    live = gh_get(path)
    if live is None:
        raise LiveError(f"{path}: not found; declare actions.permissions.enabled")
    return live["enabled"]


def _repo_variables(result: Plan, slug: str, _repo: dict, declared: list) -> None:
    path = f"repos/{slug}/actions/variables"
    _variables(result, "variables", path, declared, _live_variables(path))


def _live_variables(path: str) -> dict[str, str]:
    return {
        entry["name"].upper(): entry["value"] for entry in gh_list(path, "variables")
    }


def _variables(
    result: Plan, where: str, path: str, declared: list, live: dict[str, str]
) -> None:
    for item in declared:
        name = item["name"]
        if "value" not in item:
            if name.upper() not in live:
                result.skip(f"{where}[{name}]: missing, and no value is declared")
            continue
        body = {"name": name, "value": item["value"]}
        if name.upper() not in live:
            result.calls.append(Call("POST", path, body))
        elif item["value"] != live[name.upper()]:
            target = f"{path}/{quote(name, safe='')}"
            result.calls.append(Call("PATCH", target, body))


def _apps(result: Plan, slug: str, repo: dict, declared: list) -> None:
    _drifts(result, "apps", slug, repo, declared)


_PLANNERS = {
    "repository": _repository,
    "security": _security,
    "branches": _branches,
    "environments": _environments,
    "labels": _labels,
    "actions": _actions,
    "variables": _repo_variables,
    "apps": _apps,
}
