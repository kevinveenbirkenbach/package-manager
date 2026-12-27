from __future__ import annotations

import os
from collections import defaultdict
from collections.abc import Iterable

from pkgmgr.core.git import run

from ..git_ops import files_of, pathspecs


def entries_of(files: Iterable[str]) -> dict[str, str]:
    """
    Args:
        files: paths, also of missing files.

    Returns:
        What the index holds of them, by their names from the top of the repository,
        as git update-index reads it.
    """
    listing = ["ls-files", "--stage", "--full-name", "-z", "--"]
    named = pathspecs([*files])
    listed = run([*listing, *named]) if named else ""
    found: defaultdict[str, str] = defaultdict(str)
    for entry in filter(None, listed.split("\0")):
        found[entry.partition("\t")[2]] += f"{entry}\0"
    return dict(found)


def changes_of(commit: str) -> dict[str, tuple[str, str]]:
    """
    Returns:
        The files that a commit changes, by their names from the top of the
        repository, with their entries before it and in it as entries_of gives them;
        an empty one where the file is not there.
    """
    files = pathspecs(files_of(commit))
    listing = ("diff-tree", "-r", "--root", "--no-commit-id", "--raw", "--no-abbrev")
    listed = run([*listing, "-z", commit, "--", *files]) if files else ""
    fields = listed.split("\0")
    found: dict[str, tuple[str, str]] = {}
    for raw, path in zip(fields[::2], fields[1::2]):
        modes = raw[1:].split(" ")
        before, after = (
            f"{mode} {content} 0\t{path}\0" if content.strip("0") else ""
            for mode, content in zip(modes[:2], modes[2:4])
        )
        found[path] = (before, after)
    return found


def relative(files: Iterable[str]) -> list[str]:
    """
    Args:
        files: names as the index has them, from the top of the repository.
    """
    top = run(["rev-parse", "--show-prefix"])
    return sorted(os.path.relpath(path, top) for path in files)


def _gone(path: str, entry: str) -> str:
    """
    Args:
        path: a file of the index.
        entry: what the index holds of it, as git update-index reads it.

    Returns:
        The line that takes it out of the index.
    """
    return f"0 {'0' * len(entry.split()[1])}\t{path}\0"


def write_index(wanted: dict[str, str], now: dict[str, str]) -> None:
    """
    Args:
        wanted: the entries the index gets, an empty one for none.
        now: what it holds.

    Raises:
        GitRunError: another git process locks the index.
    """
    lines: list[str] = []
    for path, entry in wanted.items():
        if now.get(path, "") != entry:
            lines += [_gone(path, now[path])] if path in now else []
            lines += [entry] if entry else []
    if lines:
        info = ["update-index", "-z", "--index-info"]
        run(info, input_text="".join(lines))
