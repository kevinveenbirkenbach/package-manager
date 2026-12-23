from __future__ import annotations

import json
import os
import re
from pathlib import Path

from pkgmgr.core.lock import write_atomic

from .errors import RotationError

SAFE_PLAIN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/+=@-]*$")
UNSUPPORTED_STARTS = ("!", "|", ">", "&", "*", "[", "{")


def _line_pattern(key: str) -> re.Pattern[str]:
    return re.compile(
        rf"^(?P<head>{re.escape(key)}:[ \t]*)"
        r"(?P<value>\"(?:[^\"\\]|\\.)*\"|'(?:[^']|'')*'|[^#\s](?:\S|[ \t]+(?=[^\s#]))*)?"
        r"(?P<tail>[ \t]*(?:#[^\r\n]*)?)(?P<eol>\r?\n?)$"
    )


def _decode(raw: str) -> str:
    if raw.startswith('"'):
        return json.loads(raw)
    if raw.startswith("'"):
        return raw[1:-1].replace("''", "'")
    return raw


def _encode(value: str, old_raw: str) -> str:
    if old_raw.startswith("'"):
        return "'" + value.replace("'", "''") + "'"
    if not old_raw.startswith('"') and SAFE_PLAIN.match(value):
        return value
    return json.dumps(value)


def _find(path: Path, key: str) -> tuple[list[str], int, re.Match[str]]:
    try:
        lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    except (OSError, UnicodeDecodeError) as exc:
        raise RotationError(f"Cannot read {path}.") from exc
    pattern = _line_pattern(key)
    hits = [(index, pattern.match(line)) for index, line in enumerate(lines)]
    found = [(index, match) for index, match in hits if match]
    if len(found) != 1:
        raise RotationError(
            f"{path} must hold exactly one top-level line '{key}: <value>', found {len(found)}."
        )
    index, match = found[0]
    raw = match.group("value") or ""
    if raw.startswith(UNSUPPORTED_STARTS):
        raise RotationError(
            f"{key} in {path} is no single-line plain or quoted value; edit it by hand."
        )
    return lines, index, match


def read_value(path: Path, key: str) -> str:
    """
    Args:
        path: a YAML inventory file such as group_vars/all.yml.
        key: a top-level key holding a single-line scalar.

    Returns:
        The value, kept in memory only.
    """
    _lines, _index, match = _find(path, key)
    return _decode(match.group("value") or "")


def require_writable(path: Path) -> None:
    """
    Args:
        path: the YAML inventory file, or a symlink to it.

    Raises:
        RotationError: its directory takes no new file, so write_value would
            fail.
    """
    folder = os.path.dirname(os.path.realpath(path))
    if not os.access(folder, os.W_OK | os.X_OK):
        raise RotationError(f"Cannot write into {folder}, so {path} would stay old.")


def write_value(path: Path, key: str, value: str) -> None:
    """
    Args:
        path: the YAML inventory file, or a symlink to it, which is kept;
            every other byte stays as it is.
        key: the top-level key whose value is replaced in place.
        value: the new value, quoted like the old one where possible.

    Raises:
        RotationError: the file cannot be written.
    """
    lines, index, match = _find(path, key)
    encoded = _encode(value, match.group("value") or "")
    tail = match.group("tail")
    if tail.startswith("#"):
        tail = " " + tail
    lines[index] = f"{match.group('head')}{encoded}{tail}{match.group('eol')}"
    try:
        write_atomic(os.path.realpath(path), "".join(lines))
    except OSError as exc:
        raise RotationError(f"Cannot write {path}: {exc.strerror}.") from exc
