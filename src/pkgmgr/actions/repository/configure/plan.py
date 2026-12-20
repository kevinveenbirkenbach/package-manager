from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from .check import (
    environment_reviewers,
    environment_rules,
    repository,
    section_report,
)
from .live import LiveError, Unreadable, gh_get, gh_list

NOT_APPLIED = "not applied by this pkgmgr version"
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
        skipped: One line per declared part no write is planned for, and why.
        holding: Parts whose declared state this run cannot reach; archiving
            waits for them.
    """

    calls: list[Call] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    holding: list[str] = field(default_factory=list)

    def skip(self, line: str) -> None:
        if line not in self.skipped:
            self.skipped.append(line)

    def hold(self, part: str, line: str) -> None:
        self.skip(line)
        if part not in self.holding:
            self.holding.append(part)


def plan(declaration: dict[str, Any], slug: str) -> Plan:
    """
    Args:
        declaration: The merged declaration that load() returned.
        slug: owner/name of the GitHub repository to write to.

    Returns:
        The writes for every part --check reports as drift, none for a part
        that matches; only GET requests are made.

    Raises:
        LiveError: The repository cannot be read, or a declared reviewer
            does not exist.
    """
    repo = repository(slug)
    result = Plan()
    for section, planner in _PLANNERS.items():
        if section not in declaration:
            continue
        seen = _seen_by(section, repo, declaration)
        _guarded(result, section, planner, (result, slug, seen, declaration[section]))
    _archive_last(result, slug)
    return result


def _archive_last(result: Plan, slug: str) -> None:
    archive = Call("PATCH", f"repos/{slug}", {"archived": True})
    if archive not in result.calls:
        return
    result.calls.remove(archive)
    if result.holding:
        held = "repository.archived: not written while these parts are unresolved"
        result.skip(f"{held}: {', '.join(result.holding)}")
    else:
        result.calls.append(archive)


def _guarded(result: Plan, where: str, step: Callable, args: tuple) -> None:
    planned = len(result.calls)
    try:
        step(*args)
    except Unreadable:
        if len(result.calls) > planned:
            reason = "partly planned; the token may not read the rest"
        else:
            reason = "the token may not read it"
        result.hold(where, f"{where}: {reason}")


def _seen_by(section: str, repo: dict, declaration: dict[str, Any]) -> dict:
    if section != "branches" or "repository" not in declaration:
        return repo
    if "default_branch" not in declaration["repository"]:
        return repo
    return {**repo, "default_branch": declaration["repository"]["default_branch"]}


def _drifts(result: Plan, section: str, slug: str, repo: dict, declared: Any) -> bool:
    report = section_report(section, slug, repo, declared)
    for line in report.unverified:
        result.hold(line.rsplit(": ", 1)[0], line)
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
    if "archived" in changed:
        archived = {"archived": changed.pop("archived")}
        result.calls.append(Call("PATCH", f"repos/{slug}", archived))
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
        result.calls.append(_protection_call(slug, name, item["protection"]))


def _protection_call(slug: str, name: str, protection: dict | None) -> Call:
    path = f"repos/{slug}/branches/{quote(name, safe='')}/protection"
    if protection is None:
        return Call("DELETE", path, None)
    missing = [key for key in PROTECTION_KEYS if key not in protection]
    if missing:
        raise LiveError(
            f"branches[{name}].protection: --apply needs {', '.join(missing)}"
            "; null turns one off"
        )
    return Call("PUT", path, protection)


def _environments(result: Plan, slug: str, repo: dict, declared: list) -> None:
    for item in declared:
        where = f"environments[{item['name']}]"
        _guarded(result, where, _environment, (result, slug, repo, item))


def _environment(result: Plan, slug: str, repo: dict, item: dict) -> None:
    name = item["name"]
    path = f"repos/{slug}/environments/{quote(name, safe='')}"
    rules = {k: v for k, v in item.items() if k not in ("secrets", "variables")}
    live_environment = gh_get(path)
    if live_environment is None or _drifts(result, "environments", slug, repo, [rules]):
        body = _environment_body(slug, rules, live_environment or {})
        result.calls.append(Call("PUT", path, body))
    exists = live_environment is not None
    steps = (("variables", _environment_variables), ("secrets", _environment_secrets))
    for key, step in steps:
        if key in item:
            where = f"environments[{name}].{key}"
            _guarded(result, where, step, (result, where, item[key], path, exists))


def _environment_variables(
    result: Plan, where: str, declared: list, path: str, exists: bool
) -> None:
    live = _live_variables(f"{path}/variables") if exists else {}
    _variables(result, where, f"{path}/variables", declared, live)


def _environment_secrets(
    result: Plan, where: str, declared: list, path: str, exists: bool
) -> None:
    live = _live_secrets(f"{path}/secrets") if exists else set()
    _missing_secrets(result, where, declared, live)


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
            result.skip(f"actions.{key}: {NOT_APPLIED}")


def _permissions(result: Plan, slug: str, repo: dict, declared: dict) -> None:
    path = f"repos/{slug}/actions/permissions"
    general = {k: v for k, v in declared.items() if k not in WORKFLOW_KEYS}
    workflow = {k: v for k, v in declared.items() if k in WORKFLOW_KEYS}
    if _part_drifts(result, slug, repo, general):
        if "enabled" not in general:
            general = {"enabled": _live_enabled(path), **general}
        result.calls.append(Call("PUT", path, general))
    if _part_drifts(result, slug, repo, workflow):
        result.calls.append(Call("PUT", f"{path}/workflow", workflow))


def _part_drifts(result: Plan, slug: str, repo: dict, part: dict) -> bool:
    return bool(part) and _drifts(result, "actions", slug, repo, {"permissions": part})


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
                part = f"{where}[{name}]"
                result.hold(part, f"{part}: missing, and no value is declared")
            continue
        body = {"name": name, "value": item["value"]}
        if name.upper() not in live:
            result.calls.append(Call("POST", path, body))
        elif item["value"] != live[name.upper()]:
            target = f"{path}/{quote(name, safe='')}"
            result.calls.append(Call("PATCH", target, body))


def _repo_secrets(result: Plan, slug: str, _repo: dict, declared: list) -> None:
    live = _live_secrets(f"repos/{slug}/actions/secrets")
    _missing_secrets(result, "secrets", declared, live)


def _live_secrets(path: str) -> set[str]:
    return {entry["name"].upper() for entry in gh_list(path, "secrets")}


def _missing_secrets(result: Plan, where: str, declared: list, live: set[str]) -> None:
    for item in declared:
        if item["name"].upper() not in live:
            part = f"{where}[{item['name']}]"
            result.hold(part, f"{part}: missing; {NOT_APPLIED}")


def _later(section: str) -> Any:
    def planner(result: Plan, _slug: str, _repo: dict, _declared: Any) -> None:
        result.skip(f"{section}: {NOT_APPLIED}")

    return planner


_PLANNERS = {
    "repository": _repository,
    "security": _security,
    "branches": _branches,
    "environments": _environments,
    "labels": _labels,
    "actions": _actions,
    "secrets": _repo_secrets,
    "variables": _repo_variables,
    "apps": _later("apps"),
}
