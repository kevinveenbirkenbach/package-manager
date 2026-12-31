from __future__ import annotations

import os
import re
from datetime import datetime

from pkgmgr.actions.changelog.entries import without_links
from pkgmgr.actions.changelog.form import (
    refusal_of,
    refuse_other_form,
    refused_by_form,
)
from pkgmgr.actions.changelog.older import move_older
from pkgmgr.core.version.semver import SemVer

from .changelog_lint import (
    ChangelogLintError,
    lint_changelog_context,
    lint_changelog_entry,
    transform_changelog_message,
)
from .editor import _open_editor_for_changelog
from .textfile import write_text

H1_RE = re.compile(r"^#\s+\S", re.MULTILINE)
H2_RE = re.compile(r"^##\s+\S", re.MULTILINE)
RELEASE_RE = re.compile(
    r"^##\s+\[(v?\d+\.\d+\.\d+)\][^\n]*(.*?)(?=^##\s|\Z)", re.MULTILINE | re.DOTALL
)


def newest_entry(changelog: str) -> tuple[SemVer, str] | None:
    """
    Args:
        changelog: the text of a Markdown changelog.

    Returns:
        The version of its newest release and the text of that entry without the
        addresses of links at the end of the changelog, or None
        when it names no release.
    """
    found = RELEASE_RE.search(without_links(changelog)[0])
    return (SemVer.parse(found.group(1)), found.group(2).strip()) if found else None


def named_versions(changelog: str) -> list[SemVer]:
    """
    Args:
        changelog: the text of a Markdown changelog.

    Returns:
        The version of every entry, in the order of the file; one that has two
        entries stands there twice.
    """
    return [SemVer.parse(entry.group(1)) for entry in RELEASE_RE.finditer(changelog)]


def _at_end_of_file(entry: str) -> str:
    return entry.rstrip("\n") + "\n"


def _insert_after_h1(existing: str, entry: str) -> str:
    """
    Returns:
        existing with entry above its first H2. A file without an H1 gets one,
        and one that starts with an H2 gets entry in front.
    """
    if not existing.strip():
        return f"# Changelog\n\n{_at_end_of_file(entry)}"

    if not H1_RE.search(existing):
        return f"# Changelog\n\n{entry}{existing.lstrip()}"

    h2_match = H2_RE.search(existing)
    if h2_match is None:
        suffix = (
            ""
            if existing.endswith("\n\n")
            else ("\n" if existing.endswith("\n") else "\n\n")
        )
        return f"{existing}{suffix}{_at_end_of_file(entry)}"

    head = existing[: h2_match.start()].rstrip("\n") + "\n\n"
    tail = existing[h2_match.start() :]
    return f"{head}{entry}{tail}"


def _read_existing(changelog_path: str) -> str | None:
    """
    Args:
      changelog_path: the changelog file.

    Returns:
      Its text, an empty text when it does not exist, or None when it
      exists but cannot be read.
    """
    if not os.path.exists(changelog_path):
        return ""
    try:
        with open(changelog_path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[WARN] Could not read existing CHANGELOG.md: {exc}")
        return None


def _entry_for(raw: str, version: str) -> tuple[str, str]:
    """
    Args:
        raw: the text somebody gave.
        version: the version it belongs to.

    Returns:
        That text in the style of the changelog, and the whole entry with it.
    """
    today = datetime.now().astimezone().date().isoformat()
    body = transform_changelog_message(raw).strip() or f"Release {version}"
    return body, f"## [{version}] - {today}\n\n{body}\n\n"


def _findings_for(changelog_path: str, changelog: str, entry: str) -> list[str]:
    return lint_changelog_entry(changelog_path, entry) or lint_changelog_context(
        changelog_path, changelog, _insert_after_h1(changelog, entry)
    )


def _print_findings(findings: list[str]) -> None:
    print("\n[ERROR] Changelog entry is not markdown-lint clean:")
    for finding in findings:
        print(f"  - {finding}")
    print()


def _wait_for_reader() -> None:
    try:
        input("[INFO] Press Enter to re-open the editor and fix the entry...")
    except EOFError:
        print("[INFO] Re-opening the editor so you can fix the entry...")


def ask_changelog_text(changelog_path: str, new_version: str) -> str | None:
    """
    Args:
        changelog_path: the changelog the text is for.
        new_version: the version it describes.

    Returns:
        What the user wrote in the editor, in the style of the changelog, None
        when that is nothing; the editor opens again until the entry is clean.

    Raises:
        ChangelogFormError: that is nothing, and the repository needs a text.
    """
    changelog = _read_existing(changelog_path) or ""
    attempt: str | None = None
    rejected: list[str] | None = None
    while True:
        print(
            "\n[INFO] Provide the changelog entry - a leading '#' becomes "
            "a sub-heading, `code` becomes italic.\n"
        )
        raw = _open_editor_for_changelog(attempt, rejected)
        attempt, entry = _entry_for(raw, new_version)
        rejected = refused_by_form(changelog_path, raw and attempt)
        if rejected:
            print(f"\n[ERROR] {refusal_of(rejected)}\n")
        else:
            rejected = _findings_for(changelog_path, changelog, entry)
            if not rejected:
                return attempt if transform_changelog_message(raw).strip() else None
            _print_findings(rejected)
        _wait_for_reader()


def _clean_entry(
    changelog_path: str, changelog: str, message: str, version: str
) -> tuple[str, str]:
    """
    Args:
        changelog_path: the changelog.
        changelog: what it holds.
        message: the text for it.
        version: the version it belongs to.

    Returns:
        What _entry_for returns.

    Raises:
        ChangelogLintError: that would not be clean markdown.
        ChangelogFormError: it has another form than the repository asks for.
    """
    body, entry = _entry_for(message, version)
    refuse_other_form(changelog_path, body)
    findings = _findings_for(changelog_path, changelog, entry)
    if findings:
        _print_findings(findings)
        raise ChangelogLintError(
            "Provided changelog message is not markdown-lint clean."
        )
    return body, entry


def update_changelog(
    changelog_path: str,
    new_version: str,
    message: str | None = None,
    preview: bool = False,
) -> str:
    """
    Args:
        changelog_path: the changelog, which gets the entry above the older ones.
        new_version: the version of the entry.
        message: its text; without one it only names the version.
        preview: only print what would change.

    Returns:
        The text of the entry in the style of the changelog.

    Raises:
        ChangelogLintError: the message is not clean markdown; nothing changed.
        ChangelogFormError: it has another form than the repository asks for; nothing
            changed.
        ChangelogArchiveError: an older release cannot get a file of its own; nothing
            changed.
    """
    refuse_other_form(changelog_path, message)
    existing = _read_existing(changelog_path)
    changelog = existing or ""
    if message is None:
        body, entry = _entry_for("", new_version)
    else:
        body, entry = _clean_entry(changelog_path, changelog, message, new_version)

    print("\n================ CHANGELOG ENTRY ================")
    print(entry.rstrip())
    print("=================================================\n")

    if existing is None:
        print("[WARN] CHANGELOG.md is unreadable and stays unchanged.")
        return body

    text = _insert_after_h1(changelog, entry)
    text = move_older(changelog_path, text, preview, write_text)
    if preview:
        print(f"[PREVIEW] Would insert new entry for {new_version} into CHANGELOG.md")
        return body

    write_text(changelog_path, text)

    print(f"Updated CHANGELOG.md with version {new_version}")
    return body
