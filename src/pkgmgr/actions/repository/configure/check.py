from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

from .live import LiveError, Unreadable, gh_get, gh_list

SECRET_NOTE = "secret values: not compared"


@dataclass
class Report:
    """
    Attributes:
        drift: One line per declared value the live repository does not match.
        unverified: One line per declared part no API call could read.
        secrets_declared: The declaration names at least one secret.
    """

    drift: list[str] = field(default_factory=list)
    unverified: list[str] = field(default_factory=list)
    secrets_declared: bool = False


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
    repo = gh_get(f"repos/{slug}")
    if repo is None:
        raise LiveError(f"{slug}: repository not found")
    report = Report()
    for section, reader in _READERS.items():
        if section not in declaration:
            continue
        try:
            reader(report, slug, repo, declaration[section])
        except Unreadable:
            report.unverified.append(f"{section}: the token may not read it")
    return report


def _repository(report: Report, _slug: str, repo: dict, declared: dict) -> None:
    for key, value in declared.items():
        if key in repo:
            _compare(report, f"repository.{key}", value, repo[key])
        else:
            report.unverified.append(f"repository.{key}: hidden from this token")


def _security(report: Report, _slug: str, repo: dict, declared: dict) -> None:
    _compare(report, "security", declared, repo.get("security_and_analysis"))


def _branches(report: Report, slug: str, repo: dict, declared: list) -> None:
    for item in declared:
        name = repo["default_branch"] if item.get("default") else item["name"]
        if "protection" in item:
            where = f"branches[{name}].protection"
            _guarded(report, where, _branch_protection, slug, name, item["protection"])


def _branch_protection(
    report: Report, where: str, slug: str, name: str, declared: Any
) -> None:
    live = gh_get(f"repos/{slug}/branches/{quote(name, safe='')}/protection")
    if live is None and declared is not None:
        report.drift.append(f"{where}: declared, the branch is not protected")
        return
    _compare(report, where, declared, live)


def _environments(report: Report, slug: str, _repo: dict, declared: list) -> None:
    for item in declared:
        where = f"environments[{item['name']}]"
        path = f"repos/{slug}/environments/{quote(item['name'], safe='')}"
        _guarded(report, where, _environment, path, item)
        if "secrets" in item:
            report.secrets_declared = True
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


def _environment(report: Report, where: str, path: str, item: dict) -> None:
    live = gh_get(path)
    if live is None:
        report.drift.append(f"{where}: missing")
        return
    _environment_rules(report, where, item, live)


def _guarded(report: Report, where: str, reader: Any, *args: Any) -> None:
    try:
        reader(report, where, *args)
    except Unreadable:
        report.unverified.append(f"{where}: the token may not read it")


def _environment_rules(report: Report, where: str, item: dict, live: dict) -> None:
    rules = {rule["type"]: rule for rule in _protection_rules(live)}
    if "wait_timer" in item:
        timer = rules["wait_timer"]["wait_timer"] if "wait_timer" in rules else 0
        _compare(report, f"{where}.wait_timer", item["wait_timer"], timer)
    if "reviewers" in item:
        live_reviewers = [
            {"type": entry["type"], **entry["reviewer"]}
            for entry in _required_reviewers(rules)
        ]
        _reviewers(report, f"{where}.reviewers", item["reviewers"], live_reviewers)
    if "deployment_branch_policy" in item:
        _compare(
            report,
            f"{where}.deployment_branch_policy",
            item["deployment_branch_policy"],
            live.get("deployment_branch_policy"),
        )


def _protection_rules(environment: dict) -> list[dict]:
    if "protection_rules" not in environment:
        return []
    return environment["protection_rules"]


def _required_reviewers(rules: dict[str, dict]) -> list[dict]:
    if "required_reviewers" not in rules:
        return []
    return rules["required_reviewers"]["reviewers"]


def _labels(report: Report, slug: str, _repo: dict, declared: list) -> None:
    live = {label["name"]: label for label in gh_list(f"repos/{slug}/labels", None)}
    for item in declared:
        where = f"labels[{item['name']}]"
        label = live.get(item["name"])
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
            live = gh_get(f"repos/{slug}/actions/permissions")
            _compare(report, "actions.permissions", value, live)
        else:
            report.unverified.append(f"actions.{key}: no API can read it")


def _apps(report: Report, slug: str, repo: dict, declared: list) -> None:
    try:
        installations = gh_list("user/installations", "installations")
    except LiveError:
        report.unverified.append("apps: the token may not list installations")
        return
    by_slug = {entry["app_slug"]: entry["id"] for entry in installations}
    for item in declared:
        where = f"apps[{item['name']}]"
        if item["name"] not in by_slug:
            report.drift.append(f"{where}: not installed")
            continue
        path = f"user/installations/{by_slug[item['name']]}/repositories"
        try:
            repositories = gh_list(path, "repositories")
        except LiveError:
            report.unverified.append(
                f"{where}: the token may not list its repositories"
            )
            continue
        if repo["id"] not in {entry["id"] for entry in repositories}:
            report.drift.append(f"{where}: no access to {slug}")


def _repo_secrets(report: Report, slug: str, _repo: dict, declared: list) -> None:
    report.secrets_declared = True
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


def _reviewers(report: Report, where: str, declared: list, live: list) -> None:
    for wanted in declared:
        if not any(_subset(wanted, entry) for entry in live):
            report.drift.append(f"{where}: {_show(wanted)} missing")


def _compare(report: Report, where: str, declared: Any, live: Any) -> None:
    if isinstance(live, dict) and "enabled" in live and not isinstance(declared, dict):
        live = live["enabled"]
    if isinstance(declared, dict):
        if not isinstance(live, dict):
            report.drift.append(f"{where}: declared, live {_show(live)}")
            return
        for key, value in declared.items():
            _compare(report, f"{where}.{key}", value, live.get(key))
        return
    if isinstance(declared, list) and isinstance(live, list):
        declared, live = sorted(map(str, declared)), sorted(map(str, live))
    if declared != live:
        report.drift.append(f"{where}: declared {_show(declared)}, live {_show(live)}")


def _subset(wanted: dict, entry: dict) -> bool:
    return all(entry.get(key) == value for key, value in wanted.items())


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
