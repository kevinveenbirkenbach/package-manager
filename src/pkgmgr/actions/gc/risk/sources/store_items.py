from __future__ import annotations

import os

from pkgmgr.actions.branch.sweep.holds.losses import submodule_history
from pkgmgr.actions.branch.sweep.probes import _describe, _git
from pkgmgr.actions.branch.sweep.worktrees import _has_submodules
from pkgmgr.actions.gc.report.walk import walk
from pkgmgr.core.git.errors import GitRunError

from ..levels import HIGH, item

OUTSIDE = "a --shared clone outside the scanned roots may borrow its objects"
OBJECTS_KEPT = (
    "never pruned by gc: git repack --unpack-unreachable dates an unreachable "
    "object by its pack's mtime, not by how long it is unreachable, and "
    f"{OUTSIDE}"
)
KEPT_CLONE = f"clean and pushed, kept: {OUTSIDE}"
STAGED = (
    "diff-index",
    "--cached",
    "--name-only",
    "--ignore-submodules=all",
    "HEAD",
    "--",
)
UNTRACKED = ("ls-files", "--others", "--directory", "--no-empty-directory")
TRACKED = ("ls-files", "-z")
UNPUSHED = ("rev-list", "--count", "--all", "--not", "--remotes")


def _objects(path: str) -> str:
    return os.path.realpath(os.path.join(path, ".git", "objects"))


def _is_clone(path: str) -> bool:
    git_dir = os.path.join(path, ".git")
    return os.path.isdir(git_dir) and not os.path.islink(git_dir)


def _state_clones(base: str) -> list[str]:
    if os.path.islink(base):
        return []
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []
    paths = [os.path.join(base, name) for name in names]
    return [p for p in paths if not os.path.islink(p) and _is_clone(p)]


def _tree_clones(base: str) -> list[str]:
    if os.path.islink(base):
        return []
    try:
        entries = sorted(os.scandir(base), key=lambda e: e.name)
    except OSError:
        return []
    found = []
    for entry in entries:
        if entry.name == ".git" or not entry.is_dir(follow_symlinks=False):
            continue
        if _is_clone(entry.path):
            found.append(entry.path)
        elif not os.path.lexists(os.path.join(entry.path, ".git")):
            found.extend(_tree_clones(entry.path))
    return found


def clones(root: str) -> list[str]:
    """
    Args:
        root: realpath of a repository's main worktree.

    Returns:
        The standalone clones, each with a `.git` directory, directly under
        `<root>/.state` and anywhere under `<root>/.worktrees`; linked
        worktrees and symbolic links, a symlinked `.state` or `.worktrees`
        included, are left out and never descended.
    """
    return [
        *_state_clones(os.path.join(root, ".state")),
        *_tree_clones(os.path.join(root, ".worktrees")),
    ]


def _alternates(path: str) -> list[str]:
    objects = os.path.join(path, ".git", "objects")
    try:
        with open(os.path.join(objects, "info", "alternates"), encoding="utf-8") as fh:
            lines = [line.strip() for line in fh]
    except FileNotFoundError:
        return []
    return [
        os.path.realpath(os.path.join(objects, line))
        for line in lines
        if line and not line.startswith("#")
    ]


def borrowers(roots: list[str]) -> dict[str, list[str]]:
    """
    Args:
        roots: main worktree roots of the repositories to scan.

    Returns:
        Realpath of every borrowed objects directory -> the checkouts, among
        the roots and their clones, whose `objects/info/alternates` names it.

    Raises:
        OSError: when an alternates file exists but cannot be read.
    """
    found: dict[str, list[str]] = {}
    for root in roots:
        base = os.path.realpath(root)
        for path in [base, *clones(base)]:
            if not _is_clone(path):
                continue
            for objects in _alternates(path):
                paths = found.setdefault(objects, [])
                if path not in paths:
                    paths.append(path)
    return found


def _object_bytes(root: str) -> int:
    counts = dict(
        line.split(": ", 1)
        for line in _git(["count-objects", "-v"], root).splitlines()
        if ": " in line
    )
    return (int(counts["size"]) + int(counts["size-pack"])) * 1024


def _objects_reason(root: str, lenders: dict[str, list[str]]) -> str:
    borrowed = lenders.get(_objects(root))
    if borrowed:
        return f"objects borrowed by {', '.join(borrowed)}: pruning breaks them"
    return OBJECTS_KEPT


def _edited(path: str) -> bool:
    index = os.lstat(os.path.join(path, ".git", "index")).st_mtime_ns
    for name in filter(None, _git(list(TRACKED), path).split("\0")):
        try:
            changed = os.lstat(os.path.join(path, name)).st_ctime_ns
        except FileNotFoundError:
            return True
        if changed > index:
            return True
    return False


def _dirty(path: str) -> bool:
    """
    Args:
        path: a standalone clone without submodules.

    Returns:
        True when the index differs from HEAD, an untracked or ignored
        entry exists, or a tracked file is missing or changed after the
        index was written, read without hashing any work tree file.

    Raises:
        GitRunError: when a git read fails.
        OSError: when the index cannot be read.
    """
    if _git(list(STAGED), path) or _git(list(UNTRACKED), path):
        return True
    return _edited(path)


def _clone_reason(path: str, lenders: dict[str, list[str]]) -> str:
    borrowed = lenders.get(_objects(path))
    if borrowed:
        return f"objects borrowed by {', '.join(borrowed)}"
    if _has_submodules(path):
        return "changes not read: submodules, whose state the scan cannot vet"
    if _dirty(path):
        return "checkout has staged, unstaged, untracked or ignored files"
    unpushed = _git(list(UNPUSHED), path)
    if unpushed != "0":
        return f"{unpushed} commits on no remote-tracking ref"
    history = submodule_history(os.path.join(path, ".git"))
    return history.text if history else KEPT_CLONE


def _objects_item(root: str, lenders: dict[str, list[str]]) -> dict:
    return item(
        "objects",
        _objects(root),
        HIGH,
        _objects_reason(root, lenders),
        size_bytes=_object_bytes(root),
        repo=root,
        path=root,
        borrowed_by=lenders.get(_objects(root), []),
    )


def _clone_item(root: str, path: str, lenders: dict[str, list[str]]) -> dict:
    try:
        reason = _clone_reason(path, lenders)
    except (GitRunError, OSError) as exc:
        reason = f"git state unreadable: {_describe(exc)}"
    return item(
        "clone",
        path,
        HIGH,
        reason,
        size_bytes=walk(path).size_bytes,
        repo=root,
        path=path,
        borrowed_by=lenders.get(_objects(path), []),
    )


def store_items(repo_roots: list[str]) -> tuple[list[dict], list[str]]:
    """
    Args:
        repo_roots: main worktree roots of the repositories to scan.

    Returns:
        The items and the warnings. One `objects` item per root and one
        `clone` item per standalone clone under `.state` or `.worktrees`,
        each high and listed for its size only: a --shared clone outside
        the scanned roots may borrow the objects. The reason names the
        checkouts that borrow them, or for a clone what else keeps it; a
        clone with submodules is never read for changes.
    """
    roots = [os.path.realpath(root) for root in repo_roots]
    try:
        lenders = borrowers(roots)
    except OSError as exc:
        return [], [f"store items skipped: alternates unreadable: {_describe(exc)}"]
    items: list[dict] = []
    warnings: list[str] = []
    for root in roots:
        if not _is_clone(root):
            warnings.append(f"{root}: no .git directory, store items skipped")
            continue
        try:
            items.append(_objects_item(root, lenders))
        except (GitRunError, KeyError, ValueError) as exc:
            warnings.append(f"{root}: object count unreadable: {_describe(exc)}")
        items.extend(_clone_item(root, path, lenders) for path in clones(root))
    return items, warnings


def delete_store(entry: dict) -> str:
    """
    Args:
        entry: an `objects` or `clone` item of the plan; neither is ever
            pruned or removed.

    Returns:
        skipped with the reason.
    """
    if entry["kind"] == "clone":
        return f"skipped: a clone is never removed: {OUTSIDE}"
    if entry["kind"] == "objects":
        return f"skipped: objects are {OBJECTS_KEPT}"
    return f"skipped: {entry['kind']} is no store item"
