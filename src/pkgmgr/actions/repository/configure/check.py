from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from .guided import Step, app_step, policies_step
from .live import LiveError, Unreadable, gh_get, gh_list
from .merge import named_branches
from .protection import answered

NAMES_ONLY_NOTE = "secret values: not compared"
_ACTOR_KEYS = ("login", "slug", "name")


@dataclass
class Report:
    """
    Attributes:
        drift: One line per declared value the live repository does not match.
        unverified: One line per declared part no API call could read.
        unread: How many of the unverified parts leave the check incomplete;
            an App is not among them, it is a guided step to check by hand.
        guided: One step per declared setting no API can write and that is
            not in place.
        names_only: The declaration names at least one secret, which is
            compared by name only.
    """

    drift: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)
    unread: int = 0
    guided: list[Step] = field(default_factory=list)
    names_only: bool = False


def check(declaration: dict[str, Any], slug: str) -> Report:
    """
    Args:
        declaration: The merged declaration that load() returned.
        slug: owner/name of the GitHub repository to compare against.

    Returns:
        The drift between the declaration and the live repository; only
        GET requests are made.

    Raises:
        LiveError: The repository cannot be read at all.
    """
    repo = repository(slug)
    report = Report()
    for section in _READERS:
        if section in declaration:
            part = section_report(section, slug, repo, declaration[section])
            report.drift += part.drift
            report.unverified += part.unverified
            report.unread += len(part.unverified) if section != "apps" else 0
            report.guided += part.guided
            report.names_only |= part.names_only
    return report


def repository(slug: str) -> dict:
    """
    Args:
        slug: owner/name of the GitHub repository.

    Returns:
        The repository object GitHub returns for it.

    Raises:
        LiveError: The repository cannot be read at all.
    """
    repo = gh_get(f"repos/{slug}")
    if repo is None:
        raise LiveError(f"{slug}: repository not found")
    return repo


def section_report(section: str, slug: str, repo: dict, declared: Any) -> Report:
    """
    Args:
        section: Top-level declaration key, such as "labels".
        slug: owner/name of the GitHub repository.
        repo: The object repository() returned for slug.
        declared: The section's declared value, or a part of it in the same
            shape, such as one item of a list section.

    Returns:
        The drift of that part alone; only GET requests are made.
    """
    report = Report()
    try:
        _READERS[section](report, slug, repo, declared)
    except Unreadable:
        report.unverified.append(f"{section}: the token may not read it")
    return report


def _repository(report: Report, _slug: str, repo: dict, declared: dict) -> None:
    for key, value in declared.items():
        if key in repo:
            _compare(report, f"repository.{key}", value, repo[key])
        else:
            reason = "hidden from this token, or no such setting"
            report.unverified.append(f"repository.{key}: {reason}")


def _security(report: Report, _slug: str, repo: dict, declared: dict) -> None:
    if "security_and_analysis" not in repo:
        report.unverified.append("security: hidden from this token")
        return
    _compare(report, "security", declared, repo["security_and_analysis"])


def _branches(report: Report, slug: str, repo: dict, declared: list) -> None:
    for item in named_branches(declared, repo["default_branch"]):
        if "protection" in item:
            name = item["name"]
            where = f"branches[{name}].protection"
            _guarded(report, where, _branch_protection, slug, name, item["protection"])


def _branch_protection(
    report: Report, where: str, slug: str, name: str, declared: Any
) -> None:
    live = gh_get(f"repos/{slug}/branches/{quote(name, safe='')}/protection")
    if live is None and declared is not None:
        report.drift.append(f"{where}: declared, the branch is not protected")
        return
    _compare(report, where, answered(declared), live)


def _environments(report: Report, slug: str, _repo: dict, declared: list) -> None:
    for item in declared:
        where = f"environments[{item['name']}]"
        path = f"repos/{slug}/environments/{quote(item['name'], safe='')}"
        if _guarded(report, where, _environment, path, item) is False:
            continue
        if "secrets" in item:
            report.names_only = True
            _guarded(
                report,
                f"{where}.secrets",
                _secrets,
                item["secrets"],
                f"{path}/secrets",
            )
        if "variables" in item:
            _guarded(
                report,
                f"{where}.variables",
                _variables,
                item["variables"],
                f"{path}/variables",
            )


def _environment(report: Report, where: str, path: str, item: dict) -> bool:
    live = gh_get(path)
    if live is None:
        report.drift.append(f"{where}: missing")
        return False
    _environment_rules(report, where, item, live)
    return True


def _guarded(report: Report, where: str, reader: Any, *args: Any) -> Any:
    try:
        return reader(report, where, *args)
    except Unreadable:
        report.unverified.append(f"{where}: the token may not read it")
        return None


def _fold_actor(actor: Any) -> Any:
    if isinstance(actor, str):
        return actor.lower()
    if not isinstance(actor, dict):
        return actor
    return {
        key: value.lower()
        if key in ("login", "slug") and isinstance(value, str)
        else value
        for key, value in actor.items()
    }


def _environment_rules(report: Report, where: str, item: dict, live: dict) -> None:
    rules = environment_rules(live)
    if "wait_timer" in item:
        timer = rules["wait_timer"]["wait_timer"] if "wait_timer" in rules else 0
        _compare(report, f"{where}.wait_timer", item["wait_timer"], timer)
    if "reviewers" in item:
        live_reviewers = [
            {**entry["reviewer"], "type": entry["type"]}
            for entry in _required_reviewers(rules)
        ]
        _compare_list(report, f"{where}.reviewers", item["reviewers"], live_reviewers)
    if "deployment_branch_policy" in item:
        _compare(
            report,
            f"{where}.deployment_branch_policy",
            item["deployment_branch_policy"],
            live.get("deployment_branch_policy"),
        )


def environment_reviewers(environment: dict) -> list[dict]:
    """
    Args:
        environment: An environment object GitHub returned.

    Returns:
        Its required reviewers, each with type and reviewer.
    """
    return _required_reviewers(environment_rules(environment))


def environment_rules(environment: dict) -> dict[str, dict]:
    """
    Args:
        environment: An environment object GitHub returned.

    Returns:
        Its protection rules by type, such as "wait_timer".
    """
    return {rule["type"]: rule for rule in _protection_rules(environment)}


def _protection_rules(environment: dict) -> list[dict]:
    if "protection_rules" not in environment:
        return []
    return environment["protection_rules"]


def _required_reviewers(rules: dict[str, dict]) -> list[dict]:
    if "required_reviewers" not in rules:
        return []
    return rules["required_reviewers"]["reviewers"]


def _labels(report: Report, slug: str, _repo: dict, declared: list) -> None:
    live = {
        label["name"].lower(): label for label in gh_list(f"repos/{slug}/labels", None)
    }
    for item in declared:
        where = f"labels[{item['name']}]"
        label = live.get(item["name"].lower())
        if label is None:
            report.drift.append(f"{where}: missing")
            continue
        if "color" in item:
            wanted = item["color"].lstrip("#").lower()
            _compare(report, f"{where}.color", wanted, label["color"].lower())
        if "description" in item:
            _compare(
                report,
                f"{where}.description",
                item["description"],
                label["description"],
            )


def _actions(report: Report, slug: str, _repo: dict, declared: dict) -> None:
    for key, value in declared.items():
        if key == "permissions":
            _guarded(report, "actions.permissions", _action_permissions, slug, value)
        else:
            report.guided.append(policies_step(slug, key, value))


def _action_permissions(report: Report, where: str, slug: str, declared: dict) -> None:
    path = f"repos/{slug}/actions/permissions"
    try:
        live = gh_get(path)
    except Unreadable:
        _workflow_only(report, where, f"{path}/workflow", declared)
        return
    if live is None:
        report.drift.append(f"{where}: missing")
        return
    _compare(report, where, {k: v for k, v in declared.items() if k in live}, live)
    workflow = {k: v for k, v in declared.items() if k not in live}
    if workflow:
        _guarded(
            report, f"{where}.workflow", _endpoint, f"{path}/workflow", workflow, where
        )


def _workflow_only(report: Report, where: str, path: str, declared: dict) -> None:
    live = _readable(path)
    _compare(report, where, {k: v for k, v in declared.items() if k in live}, live)
    for key in declared:
        if key not in live:
            report.unverified.append(f"{where}.{key}: the token may not read it")


def _readable(path: str) -> dict:
    try:
        live = gh_get(path)
    except Unreadable:
        return {}
    if live is None:
        return {}
    return live


def _endpoint(
    report: Report, _label: str, path: str, declared: dict, where: str
) -> None:
    live = gh_get(path)
    if live is None:
        report.drift.append(f"{where}: missing")
        return
    _compare(report, where, declared, live)


def _apps(report: Report, slug: str, repo: dict, declared: list) -> None:
    try:
        installations = gh_list("user/installations", "installations")
    except LiveError:
        report.unverified.append("apps: the token may not list installations")
        report.guided += [app_step(slug, item["name"], False) for item in declared]
        return
    for item in declared:
        name = item["name"]
        ids = [entry["id"] for entry in installations if entry["app_slug"] == name]
        _app(report, slug, name, ids, repo["id"])


def _app(report: Report, slug: str, name: str, ids: list[int], repo_id: int) -> None:
    try:
        reached = any(_reaches(each, repo_id) for each in ids)
    except LiveError:
        report.unverified.append(
            f"apps[{name}]: the token may not list its repositories"
        )
        report.guided.append(app_step(slug, name, False))
        return
    if not reached:
        report.guided.append(app_step(slug, name, True))


def _reaches(installation: int, repo_id: int) -> bool:
    path = f"user/installations/{installation}/repositories"
    repositories = gh_list(path, "repositories")
    return repo_id in {entry["id"] for entry in repositories}


def _repo_secrets(report: Report, slug: str, _repo: dict, declared: list) -> None:
    report.names_only = True
    _secrets(report, "secrets", declared, f"repos/{slug}/actions/secrets")


def _repo_variables(report: Report, slug: str, _repo: dict, declared: list) -> None:
    _variables(report, "variables", declared, f"repos/{slug}/actions/variables")


def _secrets(report: Report, where: str, declared: list, path: str) -> None:
    live = {entry["name"].upper() for entry in gh_list(path, "secrets")}
    for item in declared:
        if item["name"].upper() not in live:
            report.drift.append(f"{where}[{item['name']}]: missing")


def _variables(report: Report, where: str, declared: list, path: str) -> None:
    live = {
        entry["name"].upper(): entry["value"] for entry in gh_list(path, "variables")
    }
    for item in declared:
        key = item["name"].upper()
        if key not in live:
            report.drift.append(f"{where}[{item['name']}]: missing")
        elif "value" in item:
            _compare(report, f"{where}[{item['name']}]", item["value"], live[key])


def _compare(report: Report, where: str, declared: Any, live: Any) -> None:
    if isinstance(declared, dict):
        _compare_mapping(report, where, declared, live)
        return
    live = _unwrap(live)
    if isinstance(declared, list) and isinstance(live, list):
        _compare_list(report, where, declared, live)
    elif declared != live:
        report.drift.append(f"{where}: declared {_show(declared)}, live {_show(live)}")


def _compare_list(report: Report, where: str, declared: list, live: list) -> None:
    actors = any(isinstance(entry, dict) for entry in live)
    fold = _fold_actor if actors else str
    entries = [fold(entry) for entry in live]
    present = {_identity(entry) for entry in entries}
    missing = [each for each in declared if not _listed(fold(each), present, entries)]
    if missing:
        report.drift.append(f"{where}: {_show(missing)} missing")


def _listed(item: Any, present: set[str], live: list) -> bool:
    if isinstance(item, dict):
        return any(isinstance(entry, dict) and _subset(item, entry) for entry in live)
    return _identity(item) in present


def _identity(entry: Any) -> str:
    if not isinstance(entry, dict):
        return str(entry)
    for key in _ACTOR_KEYS:
        if key in entry:
            return str(entry[key])
    return json.dumps(entry, sort_keys=True)


def _compare_mapping(report: Report, where: str, declared: dict, live: Any) -> None:
    if not isinstance(live, dict):
        report.drift.append(f"{where}: declared, live {_show(live)}")
        return
    for key, value in declared.items():
        _compare(report, f"{where}.{key}", value, live.get(key))


def _unwrap(live: Any) -> Any:
    if isinstance(live, dict) and "enabled" in live:
        return live["enabled"]
    return live


def _subset(wanted: dict, entry: dict) -> bool:
    return all(key in entry and entry[key] == value for key, value in wanted.items())


def _show(value: Any) -> str:
    if isinstance(value, dict):
        return "a mapping"
    if isinstance(value, list) and any(isinstance(item, dict) for item in value):
        return f"a list of {len(value)}"
    return repr(value)


_READERS = {
    "repository": _repository,
    "security": _security,
    "branches": _branches,
    "environments": _environments,
    "labels": _labels,
    "actions": _actions,
    "secrets": _repo_secrets,
    "variables": _repo_variables,
    "apps": _apps,
}
