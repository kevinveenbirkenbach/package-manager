from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

ENV_FILE_NAMES = (".env", "custom.env")
SKIPPED_DIRS = (".git", "node_modules", ".venv", "__pycache__")
GHO_TOKEN = re.compile(r"gho_[A-Za-z0-9]{20,}")


class LineMatcher(Protocol):
    def classify(self, line: str, new: str) -> str | None:
        """
        Returns:
            "stale" when the line carries a value other than new, "current"
            when it carries new, None when it carries no matching value.
        """
        ...

    def rewrite(self, line: str, new: str) -> str: ...


class GhoTokenMatcher:
    def classify(self, line: str, new: str) -> str | None:
        tokens = GHO_TOKEN.findall(line)
        if not tokens:
            return None
        return "current" if all(token == new for token in tokens) else "stale"

    def rewrite(self, line: str, new: str) -> str:
        return GHO_TOKEN.sub(lambda _match: new, line)


class KeyMatcher:
    """
    Args:
        keys: the variable names whose values are rotated, e.g. API_OPENAI_KEY.
    """

    def __init__(self, keys: Iterable[str]) -> None:
        names = "|".join(re.escape(key) for key in keys)
        self._pattern = re.compile(
            rf"^(?P<head>\s*(?:export\s+)?(?:{names})\s*=\s*)(?P<value>.*?)(?P<tail>\s*)$"
        )

    def _value(self, line: str) -> tuple[re.Match[str], str, str] | None:
        match = self._pattern.match(line.rstrip("\n"))
        if not match:
            return None
        raw = match.group("value")
        quote = raw[0] if len(raw) > 1 and raw[0] in "'\"" and raw[-1] == raw[0] else ""
        return match, quote, raw[1:-1] if quote else raw

    def classify(self, line: str, new: str) -> str | None:
        parsed = self._value(line)
        if not parsed or not parsed[2]:
            return None
        return "current" if parsed[2] == new else "stale"

    def rewrite(self, line: str, new: str) -> str:
        parsed = self._value(line)
        if not parsed:
            return line
        match, quote, _old = parsed
        newline = "\n" if line.endswith("\n") else ""
        return f"{match.group('head')}{quote}{new}{quote}{match.group('tail')}{newline}"


@dataclass(frozen=True)
class FileCount:
    path: Path
    stale: int
    current: int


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


def sweep(root: Path, matcher: LineMatcher, new: str) -> list[FileCount]:
    """
    Args:
        root: directory searched for .env and custom.env files.
        matcher: decides which lines carry the rotated credential.
        new: the new value, compared in memory only.

    Returns:
        One count per file with at least one matching line.
    """
    counts: list[FileCount] = []
    for path in find_env_files(root):
        kinds = [matcher.classify(line, new) for line in _read_lines(path)]
        stale, current = kinds.count("stale"), kinds.count("current")
        if stale or current:
            counts.append(FileCount(path, stale, current))
    return counts


def rewrite(counts: Iterable[FileCount], matcher: LineMatcher, new: str) -> int:
    """
    Args:
        counts: the sweep result; only files with stale lines are written.
        matcher: the matcher the sweep used.
        new: the value written in place of every stale one.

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
            if matcher.classify(line, new) == "stale":
                line = matcher.rewrite(line, new)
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
