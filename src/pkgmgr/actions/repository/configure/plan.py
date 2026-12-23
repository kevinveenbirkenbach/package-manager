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
from .guided import Step
from .live import LiveError, Unreadable, gh_get, gh_list
from .merge import named_branches
from .protection import PROTECTION_KEYS, protection_body
from .secrets import Rotation, SecretWrite, one_stdin_reader, secret_writes
from .sources import SOURCES_KEY

GENERAL_KEYS = ("enabled", "allowed_actions", "sha_pinning_required")
WORKFLOW_KEYS = ("default_workflow_permissions", "can_approve_pull_request_reviews")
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
        archive: The archiving write, sent after every other write, or None.
        skipped: One line per declared part no write is planned for, and why.
        holding: Parts whose declared state this run cannot reach; archiving
            waits for them.
        guided: The settings no API can write that are not in place yet.
    """

    calls: list[Call] = field(default_factory=list)
    secrets: list[SecretWrite] = field(default_factory=list)
    archive: Call | None = None
    skipped: list[str] = field(default_factory=list)
    holding: list[str] = field(default_factory=list)
    guided: list[Step] = field(default_factory=list)

    def ordered(self) -> list[Call | SecretWrite]:
        last = [] if self.archive is None else [self.archive]
        return [*self.calls, *self.secrets, *last]

    def skip(self, line: str) -> None:
        if line not in self.skipped:
            self.skipped.append(line)

    def hold(self, part: str, line: str) -> None:
        self.skip(line)
        if part not in self.holding:
            self.holding.append(part)


def plan(
    declaration: dict[str, Any], slug: str, rotation: Rotation, pinned: int | None
) -> Plan:
    """
    Args:
        declaration: The merged declaration that load() returned.
        slug: owner/name of the GitHub repository to write to.
        rotation: Which secrets that exist by name to send again.
        pinned: The repository id a scoped secret grant pins, or None.

    Returns:
        The writes for every part --check reports as drift, none for a part
        that matches, and every missing or rotated secret; only GET
        requests are made.

    Raises:
        LiveError: The repository cannot be read, its id is not the pinned
            one, a declared reviewer does not exist, more than one secret
            would read stdin, or a secret picked by --rotate cannot be sent
            in this run.
    """
    repo = repository(slug)
    require_pinned(slug, repo, pinned)
    result = Plan()
    for section, planner in _PLANNERS.items():
        if not declaration.get(section):
            continue
        seen = _seen_by(section, repo, declaration)
        _guarded(result, section, planner, (result, slug, seen, declaration[section]))
    _secrets(result, declaration, slug, repo, rotation)
    _archive_last(result, slug)
    return result


def require_pinned(slug: str, repo: dict, pinned: int | None) -> None:
    """
    Args:
        slug: owner/name the repository object was read for.
        repo: The repository object GitHub returned for slug.
        pinned: The repository id a scoped secret grant pins, or None.

    Raises:
        LiveError: pinned is set and the repository's id differs.
    """
    if pinned is not None and repo.get("id") != pinned:
        raise LiveError(
            f"{SOURCES_KEY}.{slug}.id: pins repository {pinned}, "
            f"but GitHub's {slug} is {repo.get('id')}"
        )


def _secrets(
    result: Plan,
    declaration: dict[str, Any],
    slug: str,
    repo: dict,
    rotation: Rotation,
) -> None:
    waiting = _waiting(result, declaration)
    writes, held = secret_writes(declaration, slug, rotation, waiting)
    for part, reason in held:
        result.hold(part, f"{part}: {reason}")
    if writes and _stays_archived(result, repo, slug):
        _hold_archived(result, writes, rotation)
    else:
        one_stdin_reader(writes)
        result.secrets = writes


def _waiting(result: Plan, declaration: dict[str, Any]) -> frozenset[str]:
    names = [item["name"] for item in declaration.get("environments") or []]
    return frozenset(
        name for name in names if f"environments[{name}]" in result.holding
    )


def _stays_archived(result: Plan, repo: dict, slug: str) -> bool:
    unarchive = Call("PATCH", f"repos/{slug}", {"archived": False})
    return bool(repo.get("archived")) and unarchive not in result.calls


def _hold_archived(result: Plan, writes: list[SecretWrite], rotation: Rotation) -> None:
    if any(rotation.picks(w.environment, w.item["name"]) for w in writes):
        raise LiveError("--rotate: the repository is archived")
    for write in writes:
        held = f"{write.part}.{write.item['name']}"
        result.hold(write.part, f"{held}: not written while the repository is archived")


def _archive_last(result: Plan, slug: str) -> None:
    archive = Call("PATCH", f"repos/{slug}", {"archived": True})
    if archive not in result.calls:
        return
    result.calls.remove(archive)
    if result.holding:
        held = "repository.archived: not written while these parts are unresolved"
        result.skip(f"{held}: {', '.join(result.holding)}")
    else:
        result.archive = archive


def _guarded(result: Plan, where: str, step: Callable, args: tuple) -> None:
    try:
        step(*args)
    except Unreadable:
        result.hold(where, f"{where}: the token may not read it")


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
    for item in named_branches(declared, repo["default_branch"]):
        if "protection" in item and _drifts(result, "branches", slug, repo, [item]):
            call = _protection_call(slug, item["name"], item["protection"])
            result.calls.append(call)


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
    return Call("PUT", path, protection_body(protection, gh_get(path) or {}))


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
    if item.get("variables"):
        where = f"environments[{name}].variables"
        exists = live_environment is not None
        args = (result, where, item["variables"], path, exists)
        _guarded(result, where, _environment_variables, args)


def _environment_variables(
    result: Plan, where: str, declared: list, path: str, exists: bool
) -> None:
    live = _live_variables(f"{path}/variables") if exists else {}
    _variables(result, where, f"{path}/variables", declared, live)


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
    rules = environment_rules(live)
    timer = rules.get("wait_timer")
    if timer is not None:
        body["wait_timer"] = timer["wait_timer"]
    if rules.get("required_reviewers", {}).get("prevent_self_review"):
        body["prevent_self_review"] = True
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
    if _part_drifts(result, slug, repo, general):
        result.calls.append(Call("PUT", path, _general_body(path, general)))
    if _part_drifts(result, slug, repo, workflow):
        target = f"{path}/workflow"
        body = {**_kept(gh_get(target), WORKFLOW_KEYS), **workflow}
        result.calls.append(Call("PUT", target, body))


def _part_drifts(result: Plan, slug: str, repo: dict, part: dict) -> bool:
    return bool(part) and _drifts(result, "actions", slug, repo, {"permissions": part})


def _general_body(path: str, declared: dict) -> dict:
    body = {**_kept(gh_get(path), GENERAL_KEYS), **declared}
    if "enabled" not in body:
        raise LiveError(f"{path}: not found; declare actions.permissions.enabled")
    return body if body["enabled"] else {"enabled": False, **declared}


def _kept(live: dict | None, keys: tuple[str, ...]) -> dict:
    return {key: live[key] for key in keys if key in live} if live else {}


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
