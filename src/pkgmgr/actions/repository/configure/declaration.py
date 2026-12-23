from __future__ import annotations

import re
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from .merge import identity, merge
from .protection import PROTECTION_NULLABLE, PROTECTION_SHAPE

DECLARATION_PATH = Path(".github") / "repository.yml"
SECRET_SOURCES = frozenset({"stdin", "prompt", "file", "pass"})
_SECRET_NAME = re.compile(r"(?!github_)[a-z_][a-z0-9_]*", re.IGNORECASE | re.ASCII)
_APP_SLUG = re.compile(r"[a-z0-9][a-z0-9-]*", re.ASCII)
_ACTIONS_KEY = re.compile(r"[a-z_][a-z0-9_]*", re.ASCII)
_TOPIC = re.compile(r"[a-z0-9][a-z0-9-]{0,49}", re.ASCII)
_NESTED = {"environments": ("secrets", "variables")}
_NULL = type(None)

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

_MAPPING_KEYS: dict[str, dict[str, type]] = {
    "actions": {"permissions": dict},
    "repository": {"archived": bool, "default_branch": str, "topics": list},
}

_ITEM_KEYS: dict[str, dict[str, Any]] = {
    "branches": {"name": str, "default": bool, "protection": (dict, _NULL)},
    "environments": {
        "name": str,
        "reviewers": [(str, dict)],
        "wait_timer": int,
        "deployment_branch_policy": dict,
        "secrets": list,
        "variables": list,
    },
    "labels": {"name": str, "color": str, "description": str},
    "secrets": {
        "name": str,
        "source": str,
        "entry": str,
        "path": str,
        "multiline": bool,
    },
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
        DeclarationError: The file or a profile it extends is invalid, or
            repo_dir is no directory.
    """
    if not repo_dir.is_dir():
        raise DeclarationError(f"{repo_dir}: no such directory")
    text = _read(repo_dir / DECLARATION_PATH)
    if text is None:
        return None
    own = _parse(text, str(DECLARATION_PATH))
    _validate(own, str(DECLARATION_PATH), allow_extends=True)
    merged: dict[str, Any] = {}
    for index, name in enumerate(own.get("extends", [])):
        merged = merge(merged, _profile(name, f"extends[{index}]"))
    body = {key: value for key, value in own.items() if key != "extends"}
    merged = merge(merged, body)
    _validate_merged(merged)
    return merged


def _validate_merged(merged: dict[str, Any]) -> None:
    environments = merged.get("environments", [])
    _unique_ignoring_case("environments", environments)
    _unique_ignoring_case("labels", merged.get("labels", []))
    _require_strict(merged.get("branches", []))
    for kind in ("secrets", "variables"):
        scopes = [(kind, merged.get(kind, []))] + [
            (f"environments[{env['name']}].{kind}", env.get(kind, []))
            for env in environments
        ]
        for path, items in scopes:
            if kind == "secrets":
                for item in items:
                    _validate_secret(
                        item, "merged declaration", f"{path}[{item['name']}]"
                    )
            _unique_ignoring_case(path, items)


def _require_strict(branches: list[dict[str, Any]]) -> None:
    for branch in branches:
        checks = (branch.get("protection") or {}).get("required_status_checks")
        if checks is not None and "strict" not in checks:
            raise DeclarationError(
                f"merged declaration: branches[{identity(branch)[1]}].protection"
                ".required_status_checks.strict: required"
            )


def _unique_ignoring_case(path: str, items: list[dict[str, Any]]) -> None:
    seen: set[str] = set()
    for item in items:
        if item["name"].upper() in seen:
            raise DeclarationError(
                f"merged declaration: {path}[{item['name']}]: GitHub ignores "
                "case in this name; declared twice"
            )
        seen.add(item["name"].upper())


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


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except UnicodeDecodeError as exc:
        raise DeclarationError(f"{DECLARATION_PATH}: not UTF-8: {exc.reason}") from exc
    except OSError as exc:
        raise DeclarationError(f"{DECLARATION_PATH}: {exc.strerror}") from exc


_MERGE_TAG = "tag:yaml.org,2002:merge"


class _UniqueKeyLoader(yaml.SafeLoader):
    pass


def _construct_unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode):
    seen: set[Any] = set()
    for key_node, _ in node.value:
        if not isinstance(key_node, yaml.ScalarNode) or key_node.tag == _MERGE_TAG:
            continue
        key = loader.construct_object(key_node, deep=True)
        if key in seen:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key_node.value!r}",
                key_node.start_mark,
            )
        seen.add(key)
    return loader.construct_mapping(node)


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping
)


def _load_unique(text: str) -> Any:
    loader = _UniqueKeyLoader(text)
    try:
        return loader.get_single_data()
    finally:
        loader.dispose()


def _parse(text: str, source: str) -> dict[str, Any]:
    try:
        data = _load_unique(text)
    except yaml.MarkedYAMLError as exc:
        mark = exc.problem_mark
        raise DeclarationError(
            f"{source}: line {mark.line + 1}, column {mark.column + 1}: {exc.problem}"
        ) from exc
    except yaml.YAMLError as exc:
        raise DeclarationError(
            f"{source}: not valid YAML ({type(exc).__name__})"
        ) from exc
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
        if key in _MAPPING_KEYS:
            _validate_mapping(value, _MAPPING_KEYS[key], source, key)
        _validate_names(key, value, source)


def _validate_names(section: str, value: Any, source: str) -> None:
    if section == "actions":
        for name in value:
            _match(_ACTIONS_KEY, name, source, f"actions.{name!r}", "a-z, 0-9, _")
    if section == "repository":
        for index, topic in enumerate(value.get("topics", [])):
            path = f"repository.topics[{index}]"
            _match(_TOPIC, topic, source, path, "a-z, 0-9, - (at most 50)")


def _validate_mapping(
    mapping: dict[str, Any], types: dict[str, type], source: str, where: str
) -> None:
    for key, expected in types.items():
        if key in mapping:
            _expect(mapping[key], expected, source, f"{where}.{key}")


def _validate_items(items: list[Any], kind: str, source: str, where: str) -> None:
    seen: set[tuple[str, str]] = set()
    for index, item in enumerate(items):
        path = f"{where}[{index}]"
        key = _validate_item(item, kind, source, path)
        _validate_protection(item.get("protection") or {}, source, f"{path}.protection")
        if key in seen:
            raise DeclarationError(f"{source}: {path}: duplicate {key[1]!r}")
        seen.add(key)


def _validate_item(item: Any, kind: str, source: str, path: str) -> tuple[str, str]:
    _expect(item, dict, source, path)
    if kind == "secrets":
        _validate_secret(item, source, path)
    _validate_keys(item, _ITEM_KEYS[kind], source, path)
    if kind == "apps" and "name" in item:
        _match(_APP_SLUG, item["name"], source, f"{path}.name", "a-z, 0-9, -")
    for nested in _NESTED.get(kind, ()):
        if nested in item:
            _validate_items(item[nested], nested, source, f"{path}.{nested}")
    key = identity(item)
    if key is None:
        wanted = "either a name or default: true" if kind == "branches" else "a name"
        raise DeclarationError(f"{source}: {path}: needs {wanted}")
    return key


def _validate_keys(
    item: dict[str, Any], allowed: dict[str, Any], source: str, path: str
) -> None:
    for key, value in item.items():
        if key not in allowed:
            raise DeclarationError(f"{source}: {path}.{key}: unknown key")
        _validate_shape(value, allowed[key], source, f"{path}.{key}")


def _validate_protection(protection: dict[str, Any], source: str, path: str) -> None:
    for key, value in protection.items():
        if value is not None or key not in PROTECTION_NULLABLE:
            _validate_shape({key: value}, PROTECTION_SHAPE, source, path)
    checks = (protection.get("required_status_checks") or {}).get("checks", [])
    for index, check in enumerate(checks):
        if "context" not in check:
            where = f"{path}.required_status_checks.checks[{index}].context"
            raise DeclarationError(f"{source}: {where}: required")


def _validate_shape(value: Any, shape: Any, source: str, path: str) -> None:
    if isinstance(shape, dict):
        _expect(value, dict, source, path)
        for key, entry in value.items():
            if key not in shape:
                raise DeclarationError(f"{source}: {path}.{key}: unknown key")
            _validate_shape(entry, shape[key], source, f"{path}.{key}")
    elif isinstance(shape, list):
        _expect(value, list, source, path)
        for index, entry in enumerate(value):
            _validate_shape(entry, shape[0], source, f"{path}[{index}]")
    else:
        _expect(value, shape, source, path)


def _validate_secret(item: dict[str, Any], source: str, path: str) -> None:
    if "value" in item:
        raise DeclarationError(
            f"{source}: {path}.value: secret values are never declared; "
            "name a source instead"
        )
    name = item.get("name")
    if not isinstance(name, str) or not _SECRET_NAME.fullmatch(name):
        raise DeclarationError(
            f"{source}: {path}.name: letters, digits and _ only, not first a "
            "digit, no GITHUB_ prefix"
        )
    kind = item.get("source")
    if not isinstance(kind, str) or kind not in SECRET_SOURCES:
        known = ", ".join(sorted(SECRET_SOURCES))
        raise DeclarationError(f"{source}: {path}.source: must be one of {known}")
    _validate_secret_path(item.get("path"), source, path)
    if kind == "pass" and "entry" not in item:
        raise DeclarationError(f"{source}: {path}.entry: required for source pass")
    if kind != "pass" and "multiline" in item:
        raise DeclarationError(f"{source}: {path}.multiline: only for source pass")


def _match(
    pattern: re.Pattern, value: Any, source: str, path: str, allowed: str
) -> None:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise DeclarationError(f"{source}: {path}: only {allowed} allowed")


def _validate_secret_path(declared: Any, source: str, path: str) -> None:
    if isinstance(declared, str) and not Path(declared).expanduser().is_absolute():
        raise DeclarationError(
            f"{source}: {path}.path: must be absolute or start with ~, "
            "never relative to where pkgmgr runs"
        )


def _expect(value: Any, kind: type | tuple[type, ...], source: str, path: str) -> None:
    if kind is int and isinstance(value, bool) or not isinstance(value, kind):
        kinds = kind if isinstance(kind, tuple) else (kind,)
        names = " or ".join(
            "null" if entry is _NULL else entry.__name__ for entry in kinds
        )
        raise DeclarationError(f"{source}: {path}: must be a {names}")
