from __future__ import annotations

import os

from pkgmgr.actions.branch.sweep.changes import _head, worktree_status
from pkgmgr.actions.branch.sweep.holds.losses import (
    ignored,
    mounted,
    operation,
    submodule_history,
)
from pkgmgr.actions.branch.sweep.model import GITLINK
from pkgmgr.actions.branch.sweep.probes import _git
from pkgmgr.actions.branch.sweep.worktrees import _worktrees
from pkgmgr.core.git.errors import GitBaseError, GitNotRepositoryError

NAMED = 5
TIPS = (
    "for-each-ref",
    "--format=%(objectname) %(refname:short)",
    "refs/heads",
    "refs/notes",
)
STASH = ("for-each-ref", "refs/stash")


def _names(items: list[str]) -> str:
    named = [item if item.isprintable() else repr(item) for item in items[:NAMED]]
    more = len(items) - len(named)
    return ", ".join(named) + (f" and {more} more" if more else "")


def _submodules(directory: str) -> list[str]:
    records = _git(["ls-files", "--stage", "-z"], directory).split("\0")
    return [r.partition("\t")[2] for r in records if r.startswith(f"{GITLINK} ")]


def _unpushed(directory: str) -> list[str]:
    tips = [line.split(" ", 1) for line in _git(list(TIPS), directory).splitlines()]
    head = _head(directory)
    if head and head not in dict(tips):
        tips.append([head, "the detached HEAD"])
    if not tips:
        return []
    revisions = [*dict(tips), "--not", "--remotes"]
    only_here = set(_git(["rev-list", *revisions], directory).split())
    return [name for tip, name in tips if tip in only_here]


def _other_checkouts(directory: str) -> list[str]:
    own = os.path.realpath(directory)
    paths = [tree.path for tree in _worktrees(directory)]
    return [path for path in paths if os.path.realpath(path) != own]


def _states(directory: str) -> list[str | None]:
    git_dir = _git(["rev-parse", "--absolute-git-dir"], directory)
    return [
        "stashed changes" if _git(list(STASH), directory) else None,
        operation(git_dir),
        submodule_history(git_dir),
        mounted(os.path.realpath(directory)),
    ]


def _losses(directory: str) -> list[str]:
    submodules = _submodules(directory)
    changed = [p for p in worktree_status(directory)[0] if p not in submodules]
    named = {
        "changed or untracked files": changed,
        "commits or git notes that are on no remote, in": _unpushed(directory),
        "other checkouts that need its git history": _other_checkouts(directory),
        "ignored files that nothing brings back": ignored(directory, []),
        "submodules, whose own work is not checked": submodules,
    }
    return [
        *(f"{what}: {_names(items)}" for what, items in named.items() if items),
        *filter(None, _states(directory)),
    ]


def unsaved_work(directory: str) -> list[str]:
    """
    Args:
        directory: absolute path of a working copy that is about to be deleted.

    Returns:
        One phrase per kind of work that would be lost with it because, as far
        as this repository knows, it exists nowhere else; or one phrase that
        says why nobody can tell. Empty when the working copy can go. An
        ignored file counts when a cleanup of worktrees keeps it as well.
    """
    if os.path.islink(directory):
        return [f"it is a symbolic link to {os.path.realpath(directory)}"]
    try:
        top = _git(["rev-parse", "--show-toplevel"], directory)
        if os.path.realpath(top) != os.path.realpath(directory):
            return [f"it is only a folder inside the git repository {top}"]
        return _losses(directory)
    except GitNotRepositoryError:
        return ["it is no git repository, so nothing shows where else its files are"]
    except UnicodeDecodeError:
        return ["a file or branch name in it is not UTF-8, so it cannot be checked"]
    except (GitBaseError, OSError) as exc:
        problem = getattr(exc, "stderr", "").strip() or str(exc)
        return [f"its state cannot be read: {problem.splitlines()[0]}"]
