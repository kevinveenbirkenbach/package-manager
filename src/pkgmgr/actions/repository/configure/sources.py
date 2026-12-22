from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .declaration import DeclarationError
from .live import LiveError

SOURCES_KEY = "repo_configure.secret_sources"


@dataclass(frozen=True)
class SourcePolicy:
    """
    Attributes:
        pass_prefixes: pass entry prefixes declared secrets may read, without
            a trailing slash.
        file_dirs: Resolved directories declared file secrets may read from.
        repository_id: The GitHub repository id a matching owner/name scope
            pins, or None when no scope matched.
    """

    pass_prefixes: tuple[str, ...]
    file_dirs: tuple[Path, ...]
    repository_id: int | None = None


def source_policy(user_config: dict[str, Any], slug: str) -> SourcePolicy:
    """
    Args:
        user_config: The user's own config, as load_user_config() returns it.
        slug: The repository's owner/name; its own allow-list under
            repo_configure.secret_sources.<owner/name> adds to the global one.

    Returns:
        The allow-list under repo_configure.secret_sources for this
        repository, with the repository id its scope pins; an absent key
        allows no pass entry and no file.

    Raises:
        DeclarationError: The allow-list is not a mapping of pass, files and
            owner/name slugs to lists of non-empty strings, a slug key has
            not exactly two non-empty parts or no positive integer id, two
            scopes matching this repository pin different ids, or a files
            directory cannot be resolved.
    """
    section = _mapping(user_config, "repo_configure", "repo_configure")
    sources = _mapping(section, "secret_sources", SOURCES_KEY)
    slugs = _slug_keys(sources)
    policy = _scope({k: v for k, v in sources.items() if k not in slugs}, SOURCES_KEY)
    for key in sorted(slugs):
        scoped = _slug_scope(sources, key)
        if key.casefold() == slug.casefold():
            policy = _combine(policy, scoped, f"{SOURCES_KEY}.{key}")
    return policy


def _combine(policy: SourcePolicy, scoped: SourcePolicy, label: str) -> SourcePolicy:
    if policy.repository_id not in (None, scoped.repository_id):
        raise DeclarationError(f"user config: {label}.id: differs for one repository")
    return SourcePolicy(
        policy.pass_prefixes + scoped.pass_prefixes,
        policy.file_dirs + scoped.file_dirs,
        scoped.repository_id,
    )


def _slug_keys(sources: dict[Any, Any]) -> set[str]:
    return {key for key in sources if isinstance(key, str) and "/" in key}


def _slug_scope(sources: dict[str, Any], key: str) -> SourcePolicy:
    label = f"{SOURCES_KEY}.{key}"
    parts = key.split("/")
    if len(parts) != 2 or not all(parts):
        raise DeclarationError(f"user config: {label}: must be one owner/name")
    scope = dict(_mapping(sources, key, label))
    pinned = scope.pop("id", None)
    if isinstance(pinned, bool) or not isinstance(pinned, int) or pinned <= 0:
        raise DeclarationError(f"user config: {label}.id: must be the repository id")
    found = _scope(scope, label)
    return SourcePolicy(found.pass_prefixes, found.file_dirs, pinned)


def _scope(scope: dict[str, Any], label: str) -> SourcePolicy:
    unknown = sorted(str(key) for key in set(scope) - {"pass", "files"})
    if unknown:
        raise DeclarationError(f"user config: {label}.{unknown[0]}: unknown key")
    prefixes = [entry.strip("/") for entry in _strings(scope, "pass", label)]
    if not all(prefixes):
        raise DeclarationError(f"user config: {label}.pass: a prefix names no entry")
    files = _strings(scope, "files", label)
    return SourcePolicy(
        tuple(prefixes), tuple(_directory(entry, label) for entry in files)
    )


def _directory(entry: str, label: str) -> Path:
    path = _resolved(entry)
    if path is None:
        raise DeclarationError(f"user config: {label}.files: cannot resolve {entry}")
    return path


def _mapping(parent: dict[str, Any], key: str, label: str) -> dict[str, Any]:
    if key not in parent or parent[key] is None:
        return {}
    if not isinstance(parent[key], dict):
        raise DeclarationError(f"user config: {label}: must be a mapping")
    return parent[key]


def _strings(sources: dict[str, Any], key: str, label: str) -> list[str]:
    if key not in sources:
        return []
    value = sources[key]
    if not isinstance(value, list) or not all(
        isinstance(entry, str) and entry for entry in value
    ):
        raise DeclarationError(f"user config: {label}.{key}: must be a list of strings")
    return value


def refusal(item: dict, policy: SourcePolicy) -> str | None:
    """
    Args:
        item: One declared secret as the declaration holds it.
        policy: What the user config allows declared sources to read.

    Returns:
        The refused pass entry or file, or None when the source is allowed.
    """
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
        The file's text, read from the descriptor whose own path the
        allow-list accepted.

    Raises:
        LiveError: The opened file is not a regular file inside an allowed
            directory, as when a symlink was swapped after the check.
        OSError: The file cannot be opened or read, or the opened
            descriptor's path cannot be read from /proc.
        UnicodeDecodeError: The file is not UTF-8.
    """
    flags = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC
    fd = os.open(Path(declared).expanduser(), flags)
    try:
        regular = stat.S_ISREG(os.fstat(fd).st_mode)
        if not regular or not _inside(Path(os.readlink(f"/proc/self/fd/{fd}")), policy):
            raise LiveError(f"file {declared} is not an allowed regular file")
        with os.fdopen(fd, encoding="utf-8", closefd=False) as handle:
            return handle.read()
    finally:
        os.close(fd)


def _file_allowed(declared: str, policy: SourcePolicy) -> bool:
    path = _resolved(declared)
    return path is not None and _inside(path, policy)


def _resolved(declared: str) -> Path | None:
    try:
        return Path(declared).expanduser().resolve()
    except (OSError, RuntimeError, ValueError):
        return None


def _inside(path: Path, policy: SourcePolicy) -> bool:
    return any(path.is_relative_to(folder) for folder in policy.file_dirs)


def _pass_allowed(entry: str, policy: SourcePolicy) -> bool:
    parts = entry.split("/")
    if entry.startswith("/") or any(part in ("", ".", "..") for part in parts):
        return False
    return any(entry.startswith(prefix + "/") for prefix in policy.pass_prefixes)
