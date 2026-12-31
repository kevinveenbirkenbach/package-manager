from __future__ import annotations

import os
import re
from collections import Counter

from pkgmgr.core.text import visible

from .entries import (
    CORE,
    FILE,
    FOLDER,
    ITEM,
    LINK,
    LIST,
    RELEASE,
    SECTION,
    ChangelogArchiveError,
    Entry,
    archived,
    outline,
    refers,
    split,
    version_in,
)


def _normal(version: str) -> tuple[int, int, int, str]:
    major, minor, patch, rest = CORE.fullmatch(version).groups()
    return int(major), int(minor), int(patch), rest


def _text_of(path: str) -> str | None:
    if not os.path.lexists(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise ChangelogArchiveError(f"{visible(path)} cannot be read: {exc}.") from exc


def _refuse_doubled(entries: list[Entry], names: list[str]) -> None:
    """
    Args:
        entries: the releases in the changelog.
        names: the files with a release.

    Raises:
        ChangelogArchiveError: the changelog or the folder holds one version twice.
    """
    places = {
        "CHANGELOG.md": [(entry.version, entry.heading()) for entry in entries],
        visible(FOLDER): [(version_in(name), visible(name)) for name in names],
    }
    for place, found in places.items():
        counted = Counter(_normal(version) for version, _ in found)
        twice = [shown for version, shown in found if counted[_normal(version)] > 1]
        if twice:
            raise ChangelogArchiveError(
                f"{place} names one version twice: {', '.join(twice)}. Join the two, "
                "because each release gets one file."
            )


def _refuse_code(changelog: str) -> None:
    """
    Raises:
        ChangelogArchiveError: a code block hides where a release or the list starts.
    """
    shown = outline(changelog)
    for found in (*RELEASE.finditer(changelog), *LIST.finditer(changelog)):
        if shown[found.start()] == " ":
            raise ChangelogArchiveError(
                f"'{visible(found[0].splitlines()[0])}' in CHANGELOG.md stands in a code "
                "block. Close the block above it, or put a space in front of the line "
                "when it belongs there."
            )


def _refuse_other_sections(changelog: str, kept: int) -> None:
    """
    Raises:
        ChangelogArchiveError: a section or an address that other lines need would move
            together with a release.
    """
    head, entries, _ = split(changelog)
    for entry in entries[kept:]:
        shown = outline(entry.text)
        for section in SECTION.findall(shown)[1:]:
            raise ChangelogArchiveError(
                f"'{visible(section)}' in CHANGELOG.md would move with the release "
                f"{entry.version} above it. Write a release as '## [X.Y.Z] - YYYY-MM-DD'"
                ", and put any other section into another file."
            )
        others = "\n".join([head, *(e.text for e in entries if e is not entry)])
        for link in re.finditer(LINK, shown, re.MULTILINE):
            if refers(others, link["label"]):
                raise ChangelogArchiveError(
                    f"'{visible(link[0])}' in CHANGELOG.md would move with the release "
                    f"{entry.version}, and other lines refer to it. Put it at the end "
                    "of the file."
                )


def _refuse_other_items(changelog: str) -> None:
    """
    Raises:
        ChangelogArchiveError: the list of the older releases holds a line that writing
            it anew would lose.
    """
    lists = LIST.finditer(changelog)
    for line in (line for part in lists for line in part["lines"].split("\n")):
        item = re.fullmatch(ITEM, line)
        if line.strip() and not (item and FILE.fullmatch(item[1])):
            raise ChangelogArchiveError(
                f"'{visible(line)}' stands in the list of older releases in CHANGELOG.md"
                ", which each release writes anew. Take it out, because that list holds "
                "nothing but the link to the file of each release."
            )


def _refuse_other_text(
    folder: str, names: list[str], entries: list[Entry], older: list[Entry]
) -> None:
    """
    Args:
        folder: the folder for older releases.
        names: the files with a release there.
        entries: the releases in the changelog.
        older: those of them that move into the folder.

    Raises:
        ChangelogArchiveError: a release would stand in both places, or replace another
            text.
    """
    pages = {entry.file_name(): entry.page() for entry in older}
    there = {_normal(version_in(name)): name for name in names}
    for entry in entries:
        name = there.get(_normal(entry.version))
        if name is None:
            continue
        path = os.path.join(folder, name)
        if name not in pages or _text_of(path) != pages[name]:
            raise ChangelogArchiveError(
                f"Version {visible(entry.version)} stands in CHANGELOG.md and in "
                f"{visible(path)}. Take one of the two out, because a release stands "
                "in one place."
            )


def refuse_loss(folder: str, changelog: str, kept: int) -> None:
    """
    Args:
        folder: the folder for older releases.
        changelog: the text of the changelog.
        kept: how many releases stay in it.

    Raises:
        ChangelogArchiveError: something would get lost, stand twice or change its
            place without a word when the others move into the folder.
    """
    entries = split(changelog)[1]
    names = archived(os.listdir(folder))
    _refuse_code(changelog)
    _refuse_doubled(entries, names)
    _refuse_other_sections(changelog, kept)
    _refuse_other_items(changelog)
    _refuse_other_text(folder, names, entries, entries[kept:])
