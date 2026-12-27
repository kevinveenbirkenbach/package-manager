from __future__ import annotations

import os
import sys
from typing import Any, NamedTuple

from pkgmgr.actions.config.entries import (
    BELONGS_TO_ALL,
    Repository,
    entry_of,
    keep,
    known_entry,
    stop_if_refused,
)
from pkgmgr.actions.config.folders import folder_parts, short
from pkgmgr.actions.repository.create.parser import parse_identifier
from pkgmgr.core.git.urls import is_address, shown
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import full_identifier

OK, KNOWN, SKIP, REFUSED = "[OK]", "[KNOWN]", "[SKIP]", "[REFUSED]"


class Row(NamedTuple):
    """
    Attributes:
        tag: OK for a new entry, KNOWN, SKIP for a folder that is left out, or
            REFUSED for an argument that stops the command.
        name: the repository, or the argument as a message may show it.
        detail: more about it, "" for nothing.
        entry: the new entry.
    """

    tag: str
    name: str
    detail: str = ""
    entry: Repository | None = None


def _from_address(address: str, known: list[Repository]) -> Row:
    """
    Args:
        address: what was typed and is no folder here.
        known: the entries of the config and the new ones.

    Returns:
        What becomes of it.
    """
    try:
        entry = entry_of(parse_identifier(address))
        found = known_entry(entry, known)
    except ValueError as error:
        missing = "" if is_address(address) else "There is no such folder. "
        return Row(REFUSED, shown(address), f"{missing}{error}")
    name = full_identifier(entry)
    return Row(KNOWN, name) if found else Row(OK, name, "", entry)


def _from_folder(folder: str, base: str, known: list[Repository]) -> Row:
    """
    Args:
        folder: absolute path of what was named.
        base: the directory of the repositories.
        known: the entries of the config and the new ones.

    Returns:
        What becomes of it. A new entry gets the key `directory`, unless the
        folder lies where pkgmgr would clone the repository.
    """
    try:
        entry = entry_of(folder_parts(folder))
        found = known_entry(entry, known)
    except ValueError as error:
        return Row(SKIP, short(folder), str(error))
    name = full_identifier(entry)
    place = resolve_repo_dir(base, found or entry)
    there = os.path.realpath(place) == os.path.realpath(folder)
    if found and not there:
        return Row(SKIP, short(folder), f"{name} is known at {short(place)}")
    if found:
        return Row(KNOWN, name)
    if there:
        return Row(OK, name, "", entry)
    return Row(OK, name, f"stays in {short(folder)}", {**entry, "directory": folder})


def _judged(items: list[str], base: str, known: list[Repository]) -> list[Row]:
    rows: list[Row] = []
    for item in items:
        new = [row.entry for row in rows if row.entry]
        if item and not is_address(item) and os.path.lexists(item):
            row = _from_folder(os.path.abspath(item), base, [*known, *new])
        else:
            row = _from_address(item, [*known, *new])
        rows.append(row)
    return rows


def _report(rows: list[Row], preview: bool) -> bool:
    """
    Args:
        rows: what became of each argument.
        preview: nothing was written.

    Returns:
        Whether a folder was left out.
    """
    for row in rows:
        print(f"{row.tag:<7} {row.name}")
        if row.detail:
            print(f"        {row.detail}")
    tags = [row.tag for row in rows]
    print(
        f"{tags.count(OK)} {'to add' if preview else 'added'}, "
        f"{tags.count(KNOWN)} known, {tags.count(SKIP)} left out."
    )
    if OK in tags and not preview:
        print(BELONGS_TO_ALL)
    return SKIP in tags


def add_items(
    items: list[str], config: dict[str, Any], user_config_path: str, preview: bool
) -> None:
    """
    Args:
        items: addresses and folders.
        config: the merged config.
        user_config_path: the user config that gets the new entries.
        preview: print the entries and write nothing.

    Raises:
        SystemExit: with code 2 when an argument is refused, and then nothing is
            added; with code 1 when a folder was left out.
    """
    base = config["directories"]["repositories"]
    rows = _judged(items, base, config.get("repositories", []))
    refused = [f"{row.name}: {row.detail}" for row in rows if row.tag == REFUSED]
    stop_if_refused("config add", refused)

    new = [row.entry for row in rows if row.entry]
    if new:
        keep(new, user_config_path, preview)
    if _report(rows, preview):
        sys.exit(1)
