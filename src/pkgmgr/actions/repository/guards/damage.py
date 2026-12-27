from __future__ import annotations

import os
from collections.abc import Collection, Iterable, Iterator

from pkgmgr.actions.branch.sweep.holds.losses import (
    A_CHECKOUT,
    IGNORED,
    LARGE,
    UNREADABLE,
    Loss,
)
from pkgmgr.actions.branch.sweep.worktrees import _linked_meta, _registrations
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.text import visible

STASH_REF = "refs/stash"
LOGS = "logs/"
NOT_OWN = ("refs/remotes/", "refs/prefetch/", "refs/tags/")
PER_WORKTREE = ("refs/worktree/", "refs/bisect/", "refs/rewritten/")
BRANCHES = "refs/heads"
GRAFTS = "info/grafts"
LARGE_FILES = {"Git LFS": "lfs/objects", "git-annex": "annex/objects"}
QUOTED = ("index", "shallow", "packed-refs", "objects/info/alternates", GRAFTS)


def missing(path: str) -> bool:
    """
    Args:
        path: a path.

    Returns:
        Whether nothing is there, as for a path no file can have. False as well
        when an error, such as a closed folder or a dead mount, hides whether
        something is.
    """
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError, ValueError):
        return True
    except OSError:
        return False
    return False


def _records(common: str) -> dict[str, str]:
    base = os.path.join(common, "worktrees")
    entries = sorted(os.listdir(base)) if os.path.isdir(base) else []
    folders = {entry: os.path.join(base, entry) for entry in entries}
    return {
        entry: os.path.join(folder, "gitdir")
        for entry, folder in folders.items()
        if os.path.isdir(folder)
    }


def vet(common: str) -> None:
    """
    Args:
        common: the git directory that all checkouts of a repository share.

    Raises:
        GitBaseError: when it is not there, or when one of the QUOTED files or
            the entry of a worktree is a link to a file of another name.
        OSError: when a folder of them cannot be read.
    """
    if not os.path.isdir(common):
        raise GitBaseError(f"its git directory {common} is not there")
    quoted = [os.path.join(common, name) for name in QUOTED]
    for path in [*quoted, *_records(common).values()]:
        if os.path.basename(os.path.realpath(path)) != os.path.basename(path):
            name = os.path.relpath(path, common)
            raise GitBaseError(f"{name} in its git directory links to another file")


def _fail(error: OSError) -> None:
    raise error


def _below(git_dir: str, kind: str) -> Iterator[str]:
    start = os.path.join(git_dir, kind)
    if not os.path.isdir(start):
        yield from () if kind == BRANCHES else (kind,)
        return
    for top, _, files in os.walk(start, onerror=_fail):
        place = os.path.relpath(top, git_dir)
        yield from (f"{place}/{name}" for name in files)


def _stored(git_dir: str) -> set[str]:
    """
    Args:
        git_dir: the git directory of a checkout, or the one they share.

    Returns:
        The full names of the refs that have a file or a log there, but for
        NOT_OWN. A file in place of the folder of the branches says that git
        keeps the refs elsewhere.
    """
    found: set[str] = set()
    for start in ("refs", f"{LOGS}refs"):
        folder = os.path.join(git_dir, start)
        for name in os.listdir(folder) if os.path.isdir(folder) else []:
            if f"refs/{name}/" not in NOT_OWN:
                found.update(_below(git_dir, f"{start}/{name}"))
    return {name.removeprefix(LOGS) for name in found}


def _content(path: str) -> bytes:
    if not os.path.isfile(path):
        return b""
    try:
        with open(path, "rb") as file:
            return file.read()
    except OSError:
        return b""


def _broken_refs(git_dir: str, listed: Collection[str], own: bool) -> Iterator[str]:
    """
    Args:
        git_dir: the git directory of a checkout, or the one they share.
        listed: the full names of the refs that git lists there.
        own: whether the refs of this one checkout are meant, or all others.

    Returns:
        A text for each ref that has a file or a log and that git does not
        list. Git removes the log together with the ref. A name that only
        stands for another branch holds no commit itself.
    """
    for ref in sorted(_stored(git_dir).difference(listed)):
        name = os.path.basename(ref)
        aside = name.startswith(".") or name.endswith(".lock")
        if aside or ref.startswith(PER_WORKTREE) != own:
            continue
        if not _content(os.path.join(git_dir, ref)).startswith(b"ref:"):
            yield f"git cannot read {ref}"


def _nameless(common: str) -> Iterator[str]:
    for entry, record in _records(common).items():
        name = _content(record).strip()
        if not name or b"\0" in name:
            yield f"its worktree {entry} names no folder"


def _grafted(common: str) -> Iterator[str]:
    lines = _content(os.path.join(common, GRAFTS)).splitlines()
    if any(line.strip() and not line.startswith(b"#") for line in lines):
        yield f"{GRAFTS} hides its real history"


def _unreadable(texts: Iterable[str]) -> list[Loss]:
    return [Loss(UNREADABLE, None, visible(text)) for text in texts]


def damage(common: str, listed: Collection[str]) -> list[Loss]:
    """
    Args:
        common: the git directory that all checkouts of a repository share.
        listed: the full names of the refs that git lists there.

    Returns:
        What git passes over without an error, so that nobody can tell what is
        lost: a branch, a note, a stash or another shared ref that is broken or
        that only its log still names, a linked worktree whose entry names no
        folder, and a list of grafts, which makes git show another history than
        the one it has.

    Raises:
        OSError: when a folder of them cannot be read.
    """
    return _unreadable(
        [*_broken_refs(common, listed, False), *_nameless(common), *_grafted(common)]
    )


def own_damage(git_dir: str, listed: Collection[str]) -> list[Loss]:
    """
    Args:
        git_dir: the git directory of one checkout.
        listed: the full names of the refs that git lists in it.

    Returns:
        The refs that only this checkout has and that git passes over, as damage
        tells it of the shared ones.

    Raises:
        OSError: when a folder of them cannot be read.
    """
    return _unreadable(_broken_refs(git_dir, listed, True))


def large_files(common: str) -> list[Loss]:
    """
    Args:
        common: the git directory that all checkouts of a repository share.

    Returns:
        One entry for Git LFS and one for git-annex when it keeps content there.
        Git holds only a pointer to it and cannot tell whether a server has it.

    Raises:
        OSError: when a folder of them cannot be read.
    """
    stores = {tool: os.path.join(common, place) for tool, place in LARGE_FILES.items()}
    return [
        Loss(
            LARGE,
            store,
            visible(f"nothing checks whether a server has the {tool} files in {store}"),
        )
        for tool, store in stores.items()
        if os.path.isdir(store)
        and any(files for _, _, files in os.walk(store, onerror=_fail))
    ]


def _folders(files: Iterable[str]) -> list[str]:
    folders = {""}
    for file in files:
        above = os.path.dirname(file)
        while above not in folders:
            folders.add(above)
            above = os.path.dirname(above)
    return sorted(folders)


def _closed(folder: str) -> bool:
    try:
        with os.scandir(folder):
            return False
    except (FileNotFoundError, NotADirectoryError):
        return False
    except OSError:
        return True


def _foreign(directory: str, folders: list[str]) -> list[str]:
    root = os.path.realpath(directory)
    nested = [
        folder
        for folder in folders
        if folder and os.path.lexists(os.path.join(root, folder, ".git"))
    ]
    if not nested:
        return []
    known = _registrations(directory)
    return [f for f in nested if _linked_meta(known, os.path.join(root, f)) is None]


def passed_over(directory: str, tracked: Iterable[str]) -> list[Loss]:
    """
    Args:
        directory: absolute path of a checkout.
        tracked: the files git tracks there, relative to it.

    Returns:
        What git leaves out in the folders of these files without an error: the
        new files of one that cannot be listed, and a repository that somebody
        made in one and that is no linked worktree of this one.
    """
    folders = _folders(tracked)
    closed = [f for f in folders if _closed(os.path.join(directory, f))]
    return [
        *_unreadable(f"git cannot list {os.path.normpath(f)}" for f in closed),
        *(
            Loss(IGNORED, f, visible(f"{f} {A_CHECKOUT}"))
            for f in _foreign(directory, folders)
        ),
    ]
