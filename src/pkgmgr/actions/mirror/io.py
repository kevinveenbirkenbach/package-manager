from __future__ import annotations

import os
import stat
from collections.abc import Collection, Iterable, Iterator, Mapping
from itertools import chain, count
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.urls import redact_urls
from pkgmgr.core.lock import write_atomic

from .types import MirrorMap, Repository

MIRRORS = "MIRRORS"
PLAIN_FILE = "100"


class MirrorsFileError(RuntimeError):
    """A MIRRORS file that cannot be read or written safely."""


def _named(entry: Any) -> tuple[Any, Any]:
    if isinstance(entry, dict):
        return entry.get("name"), entry.get("url")
    return None, None


def load_config_mirrors(repo: Repository) -> MirrorMap:
    mirrors = repo.get("mirrors")
    if isinstance(mirrors, dict):
        pairs = list(mirrors.items())
    elif isinstance(mirrors, list):
        pairs = [_named(entry) for entry in mirrors]
    else:
        pairs = []
    return {str(name): str(url) for name, url in pairs if name and url}


def _no_plain_file(path: str) -> MirrorsFileError:
    return MirrorsFileError(
        f"{path} is a link or no plain file, so pkgmgr does not use it. Replace "
        "it with a plain text file."
    )


def _exists(path: str) -> bool:
    """
    Args:
        path: a MIRRORS file.

    Returns:
        Whether it is there.

    Raises:
        MirrorsFileError: It is no regular file: a tracked link would make
            pkgmgr read, or even replace, a file outside the repository.
    """
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(mode):
        raise _no_plain_file(path)
    return True


def _name_from(url: str, taken: Collection[str]) -> str:
    try:
        host = urlsplit(redact_urls(url)).netloc.split(":")[0]
    except ValueError:
        host = ""
    base = host or "mirror"
    names = chain([base], (f"{base}{number}" for number in count(2)))
    return next(name for name in names if name not in taken)


def _entries(path: str, text: str) -> Iterator[tuple[int, str, str]]:
    """
    Args:
        path: the MIRRORS file, for the error.
        text: its content.

    Yields:
        The line number, the name, "" when the line gives none, and the URL of
        every mirror.

    Raises:
        MirrorsFileError: A line would look different in a terminal.
    """
    for number, line in enumerate(text.splitlines(), 1):
        words = line.strip().split(None, 1)
        if not words or words[0].startswith("#"):
            continue
        if not "".join(words).isprintable():
            raise MirrorsFileError(
                f"{path}, line {number}: {redact_urls(repr(line))} holds a character "
                "that a terminal hides or acts on. Remove it."
            )
        yield number, words[0] if len(words) == 2 else "", words[-1]


def _named_mirrors(path: str, text: str) -> MirrorMap:
    """
    Args:
        path: the MIRRORS file, for the error.
        text: its content.

    Returns:
        As read_mirrors_file.

    Raises:
        MirrorsFileError: It gives two mirrors the same name, or as _entries.
    """
    entries = list(_entries(path, text))
    lines: dict[str, int] = {}
    for number, name, _url in entries:
        if name in lines:
            raise MirrorsFileError(
                f"{path}: lines {lines[name]} and {number} both use the name "
                f"{redact_urls(name)}. Give every mirror its own name."
            )
        if name:
            lines[name] = number
    mirrors: MirrorMap = {}
    for _number, name, url in entries:
        mirrors[name or _name_from(url, {*lines, *mirrors})] = url
    return mirrors


def read_mirrors_file(repo_dir: str) -> MirrorMap:
    """
    Args:
        repo_dir: directory of the checkout.

    Returns:
        The mirrors of its MIRRORS file, whose lines are `NAME URL`, or `URL`
        alone, named after its host with a name no other line has; empty
        without such a file.

    Raises:
        MirrorsFileError: The file is no plain file, cannot be read, gives two
            mirrors the same name, or would look different in a terminal, so
            that a question about an address could show another one.
    """
    path = os.path.join(repo_dir, MIRRORS)
    try:
        if not _exists(path):
            return {}
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise MirrorsFileError(f"{path} cannot be read: {exc}") from exc
    return _named_mirrors(path, text)


def read_mirrors_at(repo_dir: str, commit: str) -> MirrorMap:
    """
    Args:
        repo_dir: directory of the checkout.
        commit: a commit, or the full name of a tag, which need not be checked out.

    Returns:
        The mirrors of the MIRRORS file in that commit, as read_mirrors_file.

    Raises:
        MirrorsFileError: As read_mirrors_file raises it.
    """
    path = f"{os.path.join(repo_dir, MIRRORS)} in {commit}"
    try:
        listed = run(["ls-tree", commit, "--", MIRRORS], cwd=repo_dir)
        if not listed:
            return {}
        if not listed.startswith(PLAIN_FILE):
            raise _no_plain_file(path)
        text = run(["cat-file", "blob", f"{commit}:./{MIRRORS}"], cwd=repo_dir)
    except (GitRunError, UnicodeDecodeError) as exc:
        raise MirrorsFileError(f"{path} cannot be read: {exc}") from exc
    return _named_mirrors(path, text)


MirrorsInput = Mapping[str, str] | Iterable[str]


def write_mirrors_file(
    repo_dir: str, mirrors: MirrorsInput, preview: bool = False
) -> None:
    """
    Args:
        repo_dir: directory of the checkout.
        mirrors: names with their URLs, written as `NAME URL` in this order,
            because the first git URL is the primary one, or URLs alone, written
            sorted.
        preview: print instead of writing.

    Raises:
        MirrorsFileError: The present file is no plain file, or writing failed.
    """
    path = os.path.join(repo_dir, MIRRORS)
    if isinstance(mirrors, Mapping):
        lines = [f"{name} {url}" for name, url in mirrors.items()]
    else:
        lines = sorted(set(mirrors))
    content = "".join(f"{line}\n" for line in lines)

    try:
        exists = _exists(path)
        if preview:
            print(f"[PREVIEW] Would write MIRRORS file at {path}:")
            print(redact_urls(content))
            return
        if exists:
            write_atomic(path, content)
        else:
            with open(path, "x", encoding="utf-8") as fh:
                fh.write(content)
    except OSError as exc:
        raise MirrorsFileError(f"{path} cannot be written: {exc}") from exc
    print(f"[INFO] Wrote MIRRORS file at {path}")
