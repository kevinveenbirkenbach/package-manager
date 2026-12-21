from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

ENV_FILE_NAMES = (".env", "custom.env")
SKIPPED_DIRS = (".git", "node_modules", ".venv", "__pycache__")
GHO_TOKEN = re.compile(r"gho_[A-Za-z0-9]{20,}")
STALE, CURRENT, UNRELATED = "stale", "current", "unrelated"

IsOld = Callable[[str], bool]


class LineMatcher(Protocol):
    def values(self, line: str) -> list[str]:
        """
        Returns:
            The credential values the line carries, empty when none.
        """
        ...

    def replace_line(self, line: str, new: str, is_old: IsOld) -> str:
        """
        Returns:
            The line with every value is_old accepts replaced by new.
        """
        ...


def classify(matcher: LineMatcher, line: str, new: str, is_old: IsOld) -> str | None:
    """
    Args:
        matcher: Finds the credential values the line carries.
        line: One line of an env file.
        new: The new value, compared in memory only.
        is_old: True for a value this rotation replaces.

    Returns:
        CURRENT when the line carries only new, STALE when it carries a
        replaced value, UNRELATED when it carries another value, None when
        it carries no matching value.
    """
    values = matcher.values(line)
    if not values:
        return None
    if all(value == new for value in values):
        return CURRENT
    return STALE if any(is_old(value) for value in values) else UNRELATED


class GhoTokenMatcher:
    def values(self, line: str) -> list[str]:
        return GHO_TOKEN.findall(line)

    def replace_line(self, line: str, new: str, is_old: IsOld) -> str:
        return GHO_TOKEN.sub(
            lambda match: new if is_old(match.group()) else match.group(), line
        )


class KeyMatcher:
    """
    Args:
        keys: the variable names whose values are rotated, e.g. API_OPENAI_KEY.
    """

    def __init__(self, keys: Iterable[str]) -> None:
        names = "|".join(re.escape(key) for key in keys)
        self._pattern = re.compile(
            rf"^(?P<head>\s*(?:export\s+)?(?:{names})\s*=\s*)"
            r"(?:(?P<quote>[\"'])(?P<quoted>.*?)(?P=quote)|(?P<plain>(?:[^\s#]|(?<!\s)#).*?)?)"
            r"(?P<tail>\s+#.*|\s*)$"
        )

    def _match(self, line: str) -> re.Match[str] | None:
        return self._pattern.match(line.rstrip("\n"))

    def values(self, line: str) -> list[str]:
        match = self._match(line)
        value = match and (
            match.group("quoted") if match.group("quote") else match.group("plain")
        )
        return [value] if value else []

    def replace_line(self, line: str, new: str, is_old: IsOld) -> str:
        match = self._match(line)
        if not match:
            return line
        quote = match.group("quote") or ""
        newline = "\n" if line.endswith("\n") else ""
        return f"{match.group('head')}{quote}{new}{quote}{match.group('tail')}{newline}"


@dataclass(frozen=True)
class FileCount:
    path: Path
    stale: int
    current: int
    unrelated: int


def find_env_files(root: Path) -> list[Path]:
    found: list[Path] = []
    for directory, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIPPED_DIRS)
        for name in sorted(filenames):
            path = Path(directory) / name
            if name in ENV_FILE_NAMES and path.is_file() and not path.is_symlink():
                found.append(path)
    return found


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines(keepends=True)
    except (OSError, UnicodeDecodeError):
        return []


def sweep(root: Path, matcher: LineMatcher, new: str, is_old: IsOld) -> list[FileCount]:
    """
    Args:
        root: directory searched for .env and custom.env files.
        matcher: decides which lines carry the rotated credential.
        new: the new value, compared in memory only.
        is_old: True for a value this rotation replaces; only those are stale.

    Returns:
        One count per file with at least one matching line.
    """
    counts: list[FileCount] = []
    for path in find_env_files(root):
        kinds = [classify(matcher, line, new, is_old) for line in _read_lines(path)]
        count = FileCount(
            path, kinds.count(STALE), kinds.count(CURRENT), kinds.count(UNRELATED)
        )
        if count.stale or count.current or count.unrelated:
            counts.append(count)
    return counts


def replace_values(
    counts: Iterable[FileCount], matcher: LineMatcher, new: str, is_old: IsOld
) -> int:
    """
    Args:
        counts: the sweep result; only files with stale lines are written.
        matcher: the matcher the sweep used.
        new: the value written in place of every stale one.
        is_old: the predicate the sweep used.

    Returns:
        The number of rewritten lines.
    """
    rewritten = 0
    for count in counts:
        if not count.stale:
            continue
        lines = _read_lines(count.path)
        out = []
        for line in lines:
            if classify(matcher, line, new, is_old) == STALE:
                line = matcher.replace_line(line, new, is_old)
                rewritten += 1
            out.append(line)
        atomic_write(count.path, "".join(out))
    return rewritten


def atomic_write(path: Path, text: str) -> None:
    mode = path.stat().st_mode & 0o777
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        os.fchmod(fd, mode)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
