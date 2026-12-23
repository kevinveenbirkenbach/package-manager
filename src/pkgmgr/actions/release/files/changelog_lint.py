from __future__ import annotations

import contextlib
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter

_HEADING = re.compile(r"^\s*(#{1,6})\s+(.*?)\s*#*\s*$")
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_FINDING = re.compile(r"\bMD\d{3}\b")
_LOCATION = re.compile(r"^.*?:\d+(?::\d+)?\s+")
_NON_DASH_ITEM = re.compile(r"^\s*[*+]\s")
_MULTI_BLANK = re.compile(r"\n{3,}")
_ENTRY_LEVEL = 3


class ChangelogLintError(RuntimeError):
    """Raised when a changelog entry cannot be made markdown-lint clean."""


def transform_changelog_message(text: str) -> str:
    """Normalise a free-form release message into the changelog house style.

    Headings are pushed below the ``## [version]`` line the entry is filed
    under, so they nest instead of competing with it. Bolding them instead
    would read as a heading to markdown-lint and fail MD036. Inline ``code``
    spans become ``*italic*`` so the entry stays free of backticks.
    """
    text = _INLINE_CODE.sub(r"*\1*", text)

    out: list[str] = []
    for line in text.split("\n"):
        heading = _HEADING.match(line)
        if heading:
            level = max(len(heading.group(1)), _ENTRY_LEVEL)
            if out and out[-1].strip():
                out.append("")
            out.append(f"{'#' * level} {heading.group(2).strip()}")
            out.append("")
        else:
            out.append(line)

    joined = _MULTI_BLANK.sub("\n\n", "\n".join(out))
    return joined.strip()


def lint_changelog_entry(reference_path: str, entry: str) -> list[str]:
    """Return markdown-lint findings for *entry* (empty list when clean).

    The entry is checked inside a minimal ``# Changelog`` document so the
    result reflects only the entry, not pre-existing issues in the target
    file. ``markdownlint-cli2`` is used when available (picking up the
    target repository's own config, i.e. the same rules the repo enforces);
    otherwise a small built-in check runs.
    """
    document = f"# Changelog\n\n{entry.strip()}\n"
    if shutil.which("markdownlint-cli2"):
        return _markdownlint(reference_path, document)
    return _builtin_lint(document)


def lint_changelog_context(
    reference_path: str, existing: str, merged: str
) -> list[str]:
    """Return the findings *merged* has beyond those *existing* already has.

    Args:
        reference_path: path of the target CHANGELOG.md; its directory supplies
            the markdownlint config.
        existing: the target file before the entry is inserted.
        merged: the target file with the entry inserted.

    Returns:
        Findings of *merged* that *existing* does not produce. Empty when
        ``markdownlint-cli2`` is unavailable.
    """
    if not shutil.which("markdownlint-cli2"):
        return []
    known = Counter(
        _LOCATION.sub("", finding)
        for finding in (
            _markdownlint(reference_path, existing) if existing.strip() else []
        )
    )
    new: list[str] = []
    for finding in _markdownlint(reference_path, merged):
        key = _LOCATION.sub("", finding)
        if known[key]:
            known[key] -= 1
        else:
            new.append(finding)
    return new


def _markdownlint(reference_path: str, document: str) -> list[str]:
    directory = os.path.dirname(os.path.abspath(reference_path)) or "."
    fd, tmp_path = tempfile.mkstemp(
        suffix=".md", prefix=".pkgmgr-changelog-", dir=directory
    )
    name = os.path.basename(tmp_path)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(document)
        proc = subprocess.run(
            ["markdownlint-cli2", "--no-globs", name],
            cwd=directory,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return []
        output = f"{proc.stdout or ''}{proc.stderr or ''}"
        findings = [
            line.strip().replace(name, "changelog entry")
            for line in output.splitlines()
            if _FINDING.search(line)
        ]
        return findings or [output.strip() or "markdown-lint reported an error"]
    finally:
        with contextlib.suppress(OSError):
            os.remove(tmp_path)


def _builtin_lint(document: str) -> list[str]:
    errors: list[str] = []
    for number, line in enumerate(document.split("\n"), start=1):
        if line != line.rstrip():
            errors.append(f"line {number}: trailing whitespace (MD009)")
        if "`" in line:
            errors.append(f"line {number}: backtick is not allowed (use *italic*)")
        if _NON_DASH_ITEM.match(line):
            errors.append(f"line {number}: list items use '-' (MD004)")
    if "\n\n\n" in document:
        errors.append("multiple consecutive blank lines (MD012)")
    return errors
