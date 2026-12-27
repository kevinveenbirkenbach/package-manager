from __future__ import annotations

import os
from collections.abc import Callable
from functools import partial

from pkgmgr.actions.branch.held import _common_dir
from pkgmgr.actions.branch.sweep.changes import (
    _head,
    _index,
    _staged,
    worktree_status,
)
from pkgmgr.actions.branch.sweep.holds.losses import (
    CHANGED,
    COMMITS,
    NEW,
    STASH,
    SUBMODULES,
    UNREADABLE,
    WORKTREES,
    Loss,
    ignored,
    mounted,
    operation,
    submodule_history,
)
from pkgmgr.actions.branch.sweep.model import GITLINK, Worktree
from pkgmgr.actions.branch.sweep.probes import _git, _inside
from pkgmgr.actions.branch.sweep.worktrees import _own_git_dir
from pkgmgr.actions.repository.guards.checkouts import (
    below,
    elsewhere,
    other_checkouts,
    same_place,
    servers,
    ways,
)
from pkgmgr.actions.repository.guards.damage import (
    NOT_OWN,
    PER_WORKTREE,
    STASH_REF,
    damage,
    large_files,
    missing,
    own_damage,
    passed_over,
    vet,
)
from pkgmgr.core.git.errors import GitBaseError, GitNotRepositoryError
from pkgmgr.core.text import visible

REFS = ("for-each-ref", "--format=%(refname) %(objectname) %(refname:short)%00")
TYPES = ("for-each-ref", "--format=%(objecttype) %(refname:short)%00")
REV_LIST = ("-c", "core.commitGraph=false", "rev-list")
NAMED = 5
DETACHED = "the detached HEAD"
READ_ERRORS = (GitBaseError, OSError, UnicodeError, RecursionError)


def _printable(name: str) -> str:
    return name if name.isprintable() else repr(name)


def _named(kind: str, names: list[str]) -> list[Loss]:
    return [Loss(kind, name, _printable(name)) for name in names]


def _unreadable(reason: str) -> Loss:
    return Loss(UNREADABLE, None, visible(reason))


def _tracked(directory: str) -> dict[str, str]:
    records = _git(["ls-files", "--stage", "-z"], directory).split("\0")
    fields = [record.partition("\t") for record in records if record]
    return {path: meta.split(" ")[0] for meta, _, path in fields}


def _elsewhere_too(directory: str, paths: list[str], apart: list[str]) -> set[str]:
    """
    Args:
        directory: absolute path of a checkout.
        paths: its changed and new paths.
        apart: folders of other checkouts, relative to it.

    Returns:
        The paths that only look changed because another checkout lies there. A
        staged one is a change of this checkout all the same.
    """
    there = {
        path
        for path in paths
        if any(_inside(path.rstrip("/"), place) for place in apart)
    }
    if not there:
        return there
    index, _ = _index(directory)
    return there.difference(_staged(directory, _head(directory), index))


def _is_file(path: str) -> bool:
    return os.path.islink(path) or os.path.isfile(path)


def _files(directory: str, submodules: list[str], apart: list[str]) -> list[Loss]:
    paths, _, _, untracked = worktree_status(directory)
    first_new = len(paths) - untracked
    kinds = [CHANGED] * first_new + [NEW] * untracked
    inside = {p for p in submodules if not _is_file(os.path.join(directory, p))}
    aside = inside | _elsewhere_too(directory, paths, apart)
    return [
        Loss(kind, path, _printable(path))
        for kind, path in zip(kinds, paths)
        if path not in aside
    ]


def _ref_fields(directory: str, listing: tuple[str, ...]) -> list[list[str]]:
    records = _git(list(listing), directory).split("\0")
    return [record.removeprefix("\n").split(" ") for record in records if record]


def _refs(directory: str) -> dict[str, tuple[str, str]]:
    fields = _ref_fields(directory, REFS)
    return {
        ref: (tip, name) for ref, tip, name in fields if not ref.startswith(NOT_OWN)
    }


def _without_commit(directory: str, refs: dict[str, tuple[str, str]]) -> set[str]:
    if not refs:
        return set()
    kinds = _ref_fields(directory, (*TYPES, *refs))
    return {name for kind, name in kinds if kind != "commit"}


def _tips(directory: str, refs: dict[str, tuple[str, str]]) -> list[tuple[str, str]]:
    tips = [tip for ref, tip in refs.items() if ref != STASH_REF]
    head = _head(directory)
    if head and head not in dict(tips):
        tips.append((head, DETACHED))
    return tips


def _only_there(
    directory: str,
    tips: list[tuple[str, str]],
    refs: dict[str, tuple[str, str]],
    known: list[str],
) -> list[Loss]:
    """
    Args:
        directory: absolute path of a checkout.
        tips: commits and the names of what holds them.
        refs: those of these that are refs.
        known: what else holds commits, as arguments for git.

    Returns:
        One loss per name whose commit nothing in known has.
    """
    if not tips:
        return []
    listing = [*REV_LIST, *dict(tips), "--not", *known]
    only_here = set(_git(listing, directory).split())
    odd = _without_commit(directory, refs)
    names = [name for tip, name in tips if tip in only_here or name in odd]
    return _named(COMMITS, names)


def _own_refs(tree: str, refs: dict[str, tuple[str, str]]) -> list[Loss]:
    own = {ref: found for ref, found in refs.items() if ref.startswith(PER_WORKTREE)}
    return _only_there(tree, [*own.values()], own, [*servers(tree), "--branches"])


def _checkout_losses(directory: str, git_dir: str, apart: list[str]) -> list[Loss]:
    tracked = _tracked(directory)
    submodules = [path for path, mode in tracked.items() if mode == GITLINK]
    places = below(directory, apart)
    states = operation(git_dir), submodule_history(git_dir)
    return [
        *_files(directory, submodules, places),
        *ignored(directory, ways(directory, places)),
        *_named(SUBMODULES, submodules),
        *(state for state in states if state),
        *passed_over(directory, tracked),
    ]


def _losses(directory: str, apart: list[str]) -> list[Loss]:
    common = _common_dir(directory)
    vet(common)
    git_dir = _git(["rev-parse", "--absolute-git-dir"], directory)
    checkout = _checkout_losses(directory, git_dir, apart)
    refs = _refs(directory)
    mount = mounted(os.path.realpath(directory))
    return [
        *_only_there(directory, _tips(directory, refs), refs, servers(directory)),
        *([Loss(STASH, None, "stashed changes")] if STASH_REF in refs else []),
        *checkout,
        *([mount] if mount else []),
        *damage(common, refs),
        *own_damage(git_dir, refs),
        *large_files(common),
    ]


def _loose(directory: str, head: str | None) -> list[Loss]:
    if head is None:
        return []
    known = [*servers(directory), "--branches"]
    return _only_there(directory, [(head, DETACHED)], {}, known)


def _worktree_losses(directory: str, tree: str, apart: list[str]) -> list[Loss]:
    owner, git_dir = _own_git_dir(tree)
    if owner != os.path.realpath(_common_dir(directory)):
        return [_unreadable(f"it belongs to the git repository {owner}")]
    refs = _refs(tree)
    return [
        *_loose(tree, _head(tree)),
        *_own_refs(tree, refs),
        *_checkout_losses(tree, git_dir, apart),
        *own_damage(git_dir, refs),
    ]


def _recorded(directory: str, tree: Worktree) -> list[Loss]:
    """
    Args:
        directory: absolute path of a working copy.
        tree: another checkout that git lists for its repository.

    Returns:
        What git still knows of it, whatever is in its folder now.
    """
    return _loose(directory, tree.head if tree.branch is None else None)


def _misplaced(directory: str) -> Loss | None:
    if os.path.islink(directory):
        return _unreadable(f"it is a symbolic link to {os.path.realpath(directory)}")
    top = _git(["rev-parse", "--show-toplevel"], directory)
    if os.path.realpath(top) != os.path.realpath(directory):
        return _unreadable(f"it is only a folder inside the git repository {top}")
    return None


def _reason(error: Exception) -> str:
    if isinstance(error, GitNotRepositoryError):
        return "it is no git repository, so nothing shows where else its files are"
    if isinstance(error, UnicodeError):
        return "a file or branch name in it is not UTF-8, so it cannot be checked"
    problem = getattr(error, "stderr", "").strip() or str(error)
    return f"its state cannot be read: {problem.splitlines()[0]}"


def _judged(directory: str, read: Callable[[], list[Loss]]) -> list[Loss]:
    try:
        misplaced = _misplaced(directory)
        return [misplaced] if misplaced else read()
    except READ_ERRORS as exc:
        return [_unreadable(_reason(exc))]


def _worktree_work(directory: str, tree: Worktree, apart: list[str]) -> list[Loss]:
    if not os.path.isabs(tree.path):
        return [_unreadable("git does not know the full path of this worktree")]
    known = _judged(directory, partial(_recorded, directory, tree))
    if missing(tree.path) or same_place(directory, tree):
        return known
    there = partial(_worktree_losses, directory, tree.path, apart)
    return list(dict.fromkeys([*known, *_judged(tree.path, there)]))


def first_names(names: list[str]) -> str:
    """
    Args:
        names: names that are fit for a terminal.

    Returns:
        The first NAMED of them, and how many more there are.
    """
    more = len(names) - NAMED
    return ", ".join(names[:NAMED]) + (f" and {more} more" if more > 0 else "")


def _repository_losses(directory: str) -> list[Loss]:
    losses = _losses(directory, [])
    others = other_checkouts(directory)
    gone = [tree for tree in others if same_place(directory, tree)]
    paths = [tree.path for tree in others if tree not in gone]
    known = [loss for tree in gone for loss in _recorded(directory, tree)]
    return [*dict.fromkeys([*losses, *known]), *_named(WORKTREES, paths)]


def unsaved_work(directory: str) -> list[Loss]:
    """
    Args:
        directory: absolute path of a working copy that is about to be deleted.

    Returns:
        Everything that would be lost with it because, as far as this
        repository knows, it exists nowhere else; or one UNREADABLE loss that
        says why nobody can tell. Empty when the working copy can go. An
        ignored file counts when a cleanup of worktrees keeps it as well.
    """
    return _judged(directory, partial(_repository_losses, directory))


def unsaved_by_checkout(directory: str) -> list[tuple[Worktree | None, list[Loss]]]:
    """
    Args:
        directory: absolute path of a working copy.

    Returns:
        What unsaved_work finds there but for the other checkouts, beside None,
        and then each of these with what only that one holds; empty when
        nothing is at directory. A checkout that lies in another one is no loss
        of it. Branches, stashes and notes belong to the repository and count
        once. A checkout whose folder is gone can still hold the commits of a
        detached HEAD.
    """
    if missing(directory):
        return []
    try:
        others = elsewhere(directory)
    except READ_ERRORS as exc:
        return [(None, [_unreadable(_reason(exc))])]
    apart = [directory, *(tree.path for tree in others)]
    own = _judged(directory, partial(_losses, directory, apart[1:]))
    return [
        (None, own),
        *((tree, _worktree_work(directory, tree, apart)) for tree in others),
    ]
