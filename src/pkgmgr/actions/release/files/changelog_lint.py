from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

from pkgmgr.core.text import visible

LINTER = "markdownlint-cli2"
RULES = (
    ".markdownlint.jsonc",
    ".markdownlint.json",
    ".markdownlint.yaml",
    ".markdownlint.yml",
    ".markdownlint.cjs",
    ".markdownlint.mjs",
)
SETTINGS = (
    ".markdownlint-cli2.jsonc",
    ".markdownlint-cli2.yaml",
    ".markdownlint-cli2.cjs",
    ".markdownlint-cli2.mjs",
)
PROGRAMS = {".cjs", ".mjs"}
ENTRY = "entry.md"
PACKAGES = "node_modules"
_HEADING = re.compile(r"^\s*(#{1,6})\s+(.*?)\s*#*\s*$")
_INLINE_CODE = re.compile(r"`([^`\n]+)`")
_FINDING = re.compile(r"\bMD\d{3}\b")
_LOCATION = re.compile(r"^.*?:\d+(?::\d+)?\s+")
_NON_DASH_ITEM = re.compile(r"^\s*[*+]\s")
_MULTI_BLANK = re.compile(r"\n{3,}")
_COMMENT = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.DOTALL)
_LAST_COMMA = re.compile(r'("(?:\\.|[^"\\])*")|,(?=\s*[}\]])')
_ENTRY_LEVEL = 3


class ChangelogLintError(RuntimeError):
    pass


def transform_changelog_message(text: str) -> str:
    """
    Args:
        text: what somebody wrote about a release.

    Returns:
        It in the style of the changelog. A heading gets below the `## [version]`
        line of its entry, because a bold line instead of it would fail MD036,
        and inline code becomes italic.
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


def _json_with_comments(text: str) -> Any:
    for extra in (_COMMENT, _LAST_COMMA):
        text = extra.sub(lambda found: found[1] or "", text)
    return json.loads(text)


def _table(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _read(file: Path) -> dict[str, Any]:
    """
    Args:
        file: a file with settings of markdownlint.

    Returns:
        What it sets.

    Raises:
        ChangelogLintError: it cannot be read.
    """
    parse = yaml.safe_load if file.suffix in {".yaml", ".yml"} else _json_with_comments
    try:
        return _table(parse(file.read_text("utf-8")))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise ChangelogLintError(
            f"{visible(str(file))} holds no settings that can be read."
        ) from exc


def _source(folder: Path) -> Path | None:
    """
    Args:
        folder: the folder of a changelog.

    Returns:
        The file there that sets the rules of markdownlint, None without one. Of
        several the first name counts, as markdownlint reads them.
    """
    return next(filter(Path.is_file, map(folder.joinpath, RULES + SETTINGS)), None)


def _program(source: Path | None) -> str:
    return source.name if source and source.suffix in PROGRAMS else ""


def _rules(source: Path | None) -> dict[str, Any]:
    """
    Args:
        source: the file with the rules, None without one.

    Returns:
        The rules, which may extend those of another file.

    Raises:
        ChangelogLintError: the file cannot be read.
    """
    if source is None:
        return {}
    found = _read(source)
    rules = found if source.name in RULES else _table(found.get("config"))
    base = rules.get("extends")
    if isinstance(base, str) and (source.parent / base).is_file():
        return {**rules, "extends": str((source.parent / base).resolve())}
    return rules


def lint_changelog_entry(reference_path: str, entry: str) -> list[str]:
    """
    Args:
        reference_path: the changelog, whose folder may hold rules.
        entry: the text for it.

    Returns:
        What is wrong with the entry, in a document of its own, so that older
        entries do not count. Without markdownlint, and in a repository whose
        rules are a program, which would run here, a few rules of pkgmgr apply.

    Raises:
        ChangelogLintError: the rules of the repository cannot be read.
    """
    document = f"# Changelog\n\n{entry.strip()}\n"
    source = _source(Path(reference_path).absolute().parent)
    if not shutil.which(LINTER):
        return _builtin_lint(document)
    program = _program(source)
    if program:
        print(
            f"[WARN] {program} is a program of this repository. pkgmgr does not run "
            "it and checks the entry with a few rules of its own."
        )
        return _builtin_lint(document)
    return _markdownlint(source, document)


def lint_changelog_context(
    reference_path: str, existing: str, merged: str
) -> list[str]:
    """
    Args:
        reference_path: the changelog, whose folder may hold rules.
        existing: its text before the entry is inserted.
        merged: its text with the entry.

    Returns:
        The findings of merged that existing does not have; none where
        lint_changelog_entry does without markdownlint.

    Raises:
        ChangelogLintError: the rules of the repository cannot be read.
    """
    source = _source(Path(reference_path).absolute().parent)
    if not shutil.which(LINTER) or _program(source):
        return []
    before = _markdownlint(source, existing) if existing.strip() else []
    known = Counter(_LOCATION.sub("", finding) for finding in before)
    new: list[str] = []
    for finding in _markdownlint(source, merged):
        key = _LOCATION.sub("", finding)
        if known[key]:
            known[key] -= 1
        else:
            new.append(finding)
    return new


def _markdownlint(source: Path | None, document: str) -> list[str]:
    """
    Args:
        source: the file with the rules, which is no program, None without one.
        document: a Markdown text.

    Returns:
        What markdownlint finds in it. It runs in a folder with nothing but the
        two, because it starts programs that lie beside a document. Rules that
        extend a package of the repository see its packages, which it reads then.

    Raises:
        ChangelogLintError: the rules cannot be read.
    """
    rules = _rules(source)
    with tempfile.TemporaryDirectory(prefix="pkgmgr-changelog-") as folder:
        settings = json.dumps({"config": rules}, default=str)
        Path(folder, SETTINGS[0]).write_text(settings, encoding="utf-8")
        Path(folder, ENTRY).write_text(document, encoding="utf-8")
        if source is not None and "extends" in rules:
            Path(folder, PACKAGES).symlink_to(source.parent / PACKAGES)
        proc = subprocess.run(
            [LINTER, "--no-globs", ENTRY],
            cwd=folder,
            capture_output=True,
            text=True,
            check=False,
        )
    if proc.returncode == 0:
        return []
    output = f"{proc.stdout or ''}{proc.stderr or ''}"
    findings = [
        line.strip().replace(ENTRY, "changelog entry")
        for line in output.splitlines()
        if _FINDING.search(line)
    ]
    return findings or [output.strip() or "markdown-lint reported an error"]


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
