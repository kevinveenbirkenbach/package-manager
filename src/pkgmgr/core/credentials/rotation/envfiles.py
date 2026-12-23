from __future__ import annotations

import os
import re
import stat
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pkgmgr.core.lock import write_atomic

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

    def replace_line(self, line: str, new: str, is_old: IsOld) -> str:
        """
        Returns:
            The line with every value is_old accepts replaced by new.
        """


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
    unreadable: bool = False


def _is_file(path: Path) -> bool:
    """
    Returns:
        Whether path is a regular file or a link to one, True when that cannot
        be told.
    """
    try:
        return stat.S_ISREG(path.stat().st_mode)
    except FileNotFoundError:
        return False
    except OSError:
        return True


def find_env_files(root: Path) -> list[Path]:
    """
    Returns:
        The .env and custom.env files below root, a link as the file it leads
        to, and each directory that cannot be listed, since it may hold one.
    """
    found: list[Path] = []

    def unlisted(error: OSError) -> None:
        found.append(Path(error.filename))

    for directory, dirnames, filenames in os.walk(root, onerror=unlisted):
        dirnames[:] = sorted(name for name in dirnames if name not in SKIPPED_DIRS)
        for name in sorted(filenames):
            path = Path(directory) / name
            if name in ENV_FILE_NAMES and _is_file(path):
                found.append(Path(os.path.realpath(path)))
    return found


def _read_lines(path: Path) -> list[str] | None:
    """
    Returns:
        The lines of path with their line ends, None when it is no readable
        text file.
    """
    try:
        return path.read_bytes().decode("utf-8").splitlines(keepends=True)
    except (OSError, UnicodeDecodeError):
        return None


def sweep(root: Path, matcher: LineMatcher, new: str, is_old: IsOld) -> list[FileCount]:
    """
    Args:
        root: directory searched for .env and custom.env files.
        matcher: decides which lines carry the rotated credential.
        new: the new value, compared in memory only.
        is_old: True for a value this rotation replaces; only those are stale.

    Returns:
        One count per file with at least one matching line and one per file
        or directory that cannot be read.
    """
    counts: list[FileCount] = []
    for path in find_env_files(root):
        lines = _read_lines(path)
        if lines is None:
            counts.append(FileCount(path, 0, 0, 0, unreadable=True))
            continue
        kinds = [classify(matcher, line, new, is_old) for line in lines]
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
        lines = _read_lines(count.path) if count.stale else None
        if lines is None:
            continue
        out = []
        for line in lines:
            if classify(matcher, line, new, is_old) == STALE:
                line = matcher.replace_line(line, new, is_old)
                rewritten += 1
            out.append(line)
        write_atomic(os.path.realpath(count.path), "".join(out))
    return rewritten
