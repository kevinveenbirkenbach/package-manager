from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .declaration import DeclarationError
from .live import LiveError

if TYPE_CHECKING:
    from .secrets import SecretWrite

_KEY = "repo_configure.secret_sources"


@dataclass(frozen=True)
class SourcePolicy:
    """
    Attributes:
        pass_prefixes: pass entry prefixes declared secrets may read, without
            a trailing slash.
        file_dirs: Resolved directories declared file secrets may read from.
    """

    pass_prefixes: tuple[str, ...]
    file_dirs: tuple[Path, ...]


def source_policy(user_config: dict[str, Any]) -> SourcePolicy:
    """
    Args:
        user_config: The user's own config, as load_user_config() returns it.

    Returns:
        The allow-list under repo_configure.secret_sources; an absent key
        allows no pass entry and no file.

    Raises:
        DeclarationError: The allow-list is not a mapping of pass and files
            to lists of non-empty strings.
    """
    section = _mapping(user_config, "repo_configure", "repo_configure")
    sources = _mapping(section, "secret_sources", _KEY)
    unknown = sorted(set(sources) - {"pass", "files"})
    if unknown:
        raise DeclarationError(f"user config: {_KEY}.{unknown[0]}: unknown key")
    prefixes = [entry.strip("/") for entry in _strings(sources, "pass")]
    if not all(prefixes):
        raise DeclarationError(f"user config: {_KEY}.pass: a prefix names no entry")
    return SourcePolicy(
        tuple(prefixes),
        tuple(
            Path(entry).expanduser().resolve() for entry in _strings(sources, "files")
        ),
    )


def _mapping(parent: dict[str, Any], key: str, label: str) -> dict[str, Any]:
    if key not in parent or parent[key] is None:
        return {}
    if not isinstance(parent[key], dict):
        raise DeclarationError(f"user config: {label}: must be a mapping")
    return parent[key]


def _strings(sources: dict[str, Any], key: str) -> list[str]:
    if key not in sources:
        return []
    value = sources[key]
    if not isinstance(value, list) or not all(
        isinstance(entry, str) and entry for entry in value
    ):
        raise DeclarationError(f"user config: {_KEY}.{key}: must be a list of strings")
    return value


def check_sources(secrets: list[SecretWrite], policy: SourcePolicy) -> None:
    """
    Args:
        secrets: Every declared secret, before any value is read.
        policy: What the user config allows declared sources to read.

    Raises:
        DeclarationError: A declared pass entry or file lies outside the
            allow-list; every such secret is named.
    """
    refused = [
        f"{secret}: {reason}"
        for secret in secrets
        if (reason := _refusal(secret.item, policy)) is not None
    ]
    if refused:
        raise DeclarationError(
            f"not allowed by {_KEY} in the user config: " + "; ".join(refused)
        )


def _refusal(item: dict, policy: SourcePolicy) -> str | None:
    if item["source"] == "pass":
        entry = item["entry"]
        return None if _pass_allowed(entry, policy) else f"pass entry {entry}"
    if item["source"] == "file" and "path" in item:
        allowed = _file_allowed(item["path"], policy)
        return None if allowed else f"file {item['path']}"
    return None


def read_allowed(declared: str, policy: SourcePolicy) -> str:
    """
    Args:
        declared: The file path the declaration names.
        policy: What the user config allows declared sources to read.

    Returns:
        The file's text, read through the handle whose file the
        allow-list accepted.

    Raises:
        LiveError: The open file is not the allowed file the path resolves
            to now, as when a symlink was swapped after the check.
        OSError: The file cannot be opened or read.
        UnicodeDecodeError: The file is not UTF-8.
    """
    with Path(declared).expanduser().open(encoding="utf-8") as handle:
        opened = os.fstat(handle.fileno())
        if _allowed_inode(declared, policy) != (opened.st_dev, opened.st_ino):
            raise LiveError(f"file {declared} changed after the allow-list check")
        return handle.read()


def _allowed_inode(declared: str, policy: SourcePolicy) -> tuple[int, int] | None:
    path = _resolved(declared)
    if path is None or not _inside(path, policy):
        return None
    try:
        found = path.stat()
    except OSError:
        return None
    return found.st_dev, found.st_ino


def _file_allowed(declared: str, policy: SourcePolicy) -> bool:
    path = _resolved(declared)
    return path is not None and _inside(path, policy)


def _resolved(declared: str) -> Path | None:
    try:
        return Path(declared).expanduser().resolve()
    except (OSError, RuntimeError):
        return None


def _inside(path: Path, policy: SourcePolicy) -> bool:
    return any(path.is_relative_to(folder) for folder in policy.file_dirs)


def _pass_allowed(entry: str, policy: SourcePolicy) -> bool:
    parts = entry.split("/")
    if entry.startswith("/") or any(part in ("", ".", "..") for part in parts):
        return False
    return any(entry.startswith(prefix + "/") for prefix in policy.pass_prefixes)
