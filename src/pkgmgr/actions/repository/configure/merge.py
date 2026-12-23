from __future__ import annotations

from typing import Any


def identity(item: dict[str, Any]) -> tuple[str, str] | None:
    """
    Args:
        item: One item of a list section of a declaration.

    Returns:
        What tells the item from its neighbours: its name or the marker of
        the default branch; None when it has neither, or both.
    """
    if item.get("default") is True:
        return None if "name" in item else ("default", "default: true")
    name = item.get("name")
    return ("name", name) if isinstance(name, str) and name else None


def merge(base: Any, override: Any) -> Any:
    """
    Args:
        base: The value of the profiles.
        override: The value of the repository, or of a later profile.

    Returns:
        override laid over base: mappings key by key, lists of named items
        item by item, everything else replaced.
    """
    if isinstance(base, dict) and isinstance(override, dict):
        merged = dict(base)
        for key, value in override.items():
            merged[key] = merge(base[key], value) if key in base else value
        return merged
    if override and _named(base) and _named(override):
        return _merge_named(base, override)
    return override


def named_branches(declared: list[dict], default: str) -> list[dict]:
    """
    Args:
        declared: The branches section of a merged declaration.
        default: Name of the repository's default branch.

    Returns:
        One item per branch, each with its name: default: true stands for the
        default branch, and what an item for that branch by name declares wins
        over it key by key.
    """
    marked_first = sorted(declared, key=lambda item: "name" in item)
    named = [
        {"name": default, **{k: v for k, v in item.items() if k != "default"}}
        for item in marked_first
    ]
    return _merge_named([], named)


def _merge_named(base: list[dict], override: list[dict]) -> list[dict]:
    merged = {identity(item): item for item in base}
    for item in override:
        key = identity(item)
        base_item = merged.get(key, {})
        moved = "source" in item and base_item.get("source") != item["source"]
        merged[key] = item if moved else merge(base_item, item)
    return list(merged.values())


def _named(value: Any) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, dict) and identity(item) is not None for item in value
    )
