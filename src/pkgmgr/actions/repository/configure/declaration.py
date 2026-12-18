from __future__ import annotations

from importlib import resources
from pathlib import Path
from typing import Any

import yaml

DECLARATION_PATH = Path(".github") / "repository.yml"
SECRET_SOURCES = frozenset({"stdin", "prompt", "file", "pass"})
DEFAULT_BRANCH = "@default"

_SECTIONS: dict[str, type] = {
    "extends": list,
    "repository": dict,
    "branches": list,
    "environments": list,
    "labels": list,
    "actions": dict,
    "security": dict,
    "secrets": list,
    "variables": list,
    "apps": list,
}

_ITEM_KEYS: dict[str, dict[str, type]] = {
    "branches": {"name": str, "default": bool, "protection": dict},
    "environments": {
        "name": str,
        "reviewers": list,
        "wait_timer": int,
        "deployment_branch_policy": dict,
        "secrets": list,
        "variables": list,
    },
    "labels": {"name": str, "color": str, "description": str},
    "secrets": {"name": str, "source": str, "entry": str, "path": str},
    "variables": {"name": str, "value": str},
    "apps": {"name": str},
}


class DeclarationError(ValueError):
    pass


def profile_names() -> list[str]:
    folder = resources.files(__package__) / "profiles"
    return sorted(
        entry.name.removesuffix(".yml")
        for entry in folder.iterdir()
        if entry.name.endswith(".yml")
    )


def load(repo_dir: Path) -> dict[str, Any] | None:
    """
    Args:
        repo_dir: Root of the local repository clone.

    Returns:
        The declaration merged over its profiles, or None when the
        repository has no declaration file.

    Raises:
        DeclarationError: The file or a profile it extends is invalid.
    """
    path = repo_dir / DECLARATION_PATH
    if not path.is_file():
        return None
    own = _parse(path.read_text(encoding="utf-8"), str(DECLARATION_PATH))
    _validate(own, str(DECLARATION_PATH), allow_extends=True)
    merged: dict[str, Any] = {}
    for index, name in enumerate(own.get("extends", [])):
        merged = _merge(merged, _profile(name, f"extends[{index}]"))
    body = {key: value for key, value in own.items() if key != "extends"}
    return _merge(merged, body)


def _profile(name: Any, where: str) -> dict[str, Any]:
    if not isinstance(name, str) or name not in profile_names():
        raise DeclarationError(
            f"{DECLARATION_PATH}: {where}: unknown profile {name!r}, "
            f"known: {', '.join(profile_names())}"
        )
    source = f"profile {name}"
    text = (resources.files(__package__) / "profiles" / f"{name}.yml").read_text(
        encoding="utf-8"
    )
    data = _parse(text, source)
    _validate(data, source, allow_extends=False)
    return data


def _parse(text: str, source: str) -> dict[str, Any]:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise DeclarationError(f"{source}: not valid YAML: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise DeclarationError(f"{source}: top level must be a mapping")
    return data


def _validate(data: dict[str, Any], source: str, *, allow_extends: bool) -> None:
    for key, value in data.items():
        if key not in _SECTIONS or (key == "extends" and not allow_extends):
            raise DeclarationError(f"{source}: {key}: unknown key")
        _expect(value, _SECTIONS[key], source, key)
        if key in _ITEM_KEYS:
            _validate_items(value, key, source, key)


def _validate_items(items: list[Any], kind: str, source: str, where: str) -> None:
    seen: set[str] = set()
    for index, item in enumerate(items):
        path = f"{where}[{index}]"
        identity = _validate_item(item, kind, source, path)
        if identity in seen:
            raise DeclarationError(f"{source}: {path}: duplicate {identity!r}")
        seen.add(identity)


def _validate_item(item: Any, kind: str, source: str, path: str) -> str:
    _expect(item, dict, source, path)
    if kind == "secrets":
        _validate_secret(item, source, path)
    allowed = _ITEM_KEYS[kind]
    for key, value in item.items():
        if key not in allowed:
            raise DeclarationError(f"{source}: {path}.{key}: unknown key")
        _expect(value, allowed[key], source, f"{path}.{key}")
    for nested in ("secrets", "variables"):
        if kind == "environments" and nested in item:
            _validate_items(item[nested], nested, source, f"{path}.{nested}")
    identity = _identity(item)
    if identity is None:
        wanted = "either a name or default: true" if kind == "branches" else "a name"
        raise DeclarationError(f"{source}: {path}: needs {wanted}")
    return identity


def _validate_secret(item: dict[str, Any], source: str, path: str) -> None:
    if "value" in item:
        raise DeclarationError(
            f"{source}: {path}.value: secret values are never declared; "
            "name a source instead"
        )
    kind = item.get("source")
    if not isinstance(kind, str) or kind not in SECRET_SOURCES:
        raise DeclarationError(
            f"{source}: {path}.source: must be one of {', '.join(sorted(SECRET_SOURCES))}"
        )
    if kind == "pass" and "entry" not in item:
        raise DeclarationError(f"{source}: {path}.entry: required for source pass")


def _expect(value: Any, kind: type, source: str, path: str) -> None:
    if kind is int and isinstance(value, bool) or not isinstance(value, kind):
        raise DeclarationError(f"{source}: {path}: must be a {kind.__name__}")


def _identity(item: dict[str, Any]) -> str | None:
    if item.get("default") is True:
        return None if "name" in item else DEFAULT_BRANCH
    name = item.get("name")
    return name if isinstance(name, str) and name else None


def _merge(base: Any, override: Any) -> Any:
    if isinstance(base, dict) and isinstance(override, dict):
        merged = dict(base)
        for key, value in override.items():
            merged[key] = _merge(base[key], value) if key in base else value
        return merged
    if override and _named(base) and _named(override):
        merged_items = {_identity(item): item for item in base}
        for item in override:
            key = _identity(item)
            merged_items[key] = _merge(merged_items.get(key, {}), item)
        return list(merged_items.values())
    return override


def _named(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, dict) and _identity(item) is not None for item in value
    )
