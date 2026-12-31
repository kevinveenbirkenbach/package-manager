from __future__ import annotations

import os
import time

from pkgmgr.actions.worktree.hooks import DISPOSABLE
from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.text import visible

from ..changes import digest
from ..model import (
    DOCKER_UNAVAILABLE,
    FORGE_UNANSWERED,
    FORGE_UNAVAILABLE,
    IGNORED_UNREADABLE,
    LOCK_PID,
    STATUS_FAILED,
    Candidate,
    Item,
    Repo,
    Worktree,
)
from ..probes import _busy, _describe, _git, _inside
from ..worktrees import SUBMODULES, _linked_meta
from . import losses
from .stacks import _running_skip, _shared_skip


def _lock_skip(reason: str | None, host_ns: bool) -> str | None:
    if reason is None:
        return None
    match = LOCK_PID.search(reason)
    if not match:
        return f"lock: {reason or 'without reason'}"
    if not host_ns:
        return "lock: liveness unknown"
    pid = int(match.group(1))
    return f"lock: pid {pid} alive" if os.path.exists(f"/proc/{pid}") else None


def _forge_skip(repo: Repo, item: Item, tree: Worktree | None) -> str | None:
    """
    Args:
        repo: the planned repository with its forge facts.
        item: the classified item.
        tree: the worktree holding its branch, or None.

    Returns:
        FORGE_UNANSWERED when the forge was asked in vain, whatever the item is.
        FORGE_UNAVAILABLE when it was not asked, for want of a token, except for
        a branch that no worktree holds, without upstream and remote branch,
        merged into the default by ancestry; None otherwise.
    """
    if repo.forge.unanswered:
        return FORGE_UNANSWERED
    if not repo.forge.unavailable:
        return None
    local = tree is None and item.upstream is None and not item.remotes
    return None if local and item.merged_by == "ancestor" else FORGE_UNAVAILABLE


def _said(loss: losses.Loss | None) -> str | None:
    return loss.text if loss else None


def _operation_skip(c: Candidate, tree: Worktree) -> str | None:
    meta = _linked_meta(c.snapshot[4], tree.path)
    return _said(losses.operation(meta)) if meta else None


def _locked_below(c: Candidate, tree: Worktree) -> str | None:
    """
    Args:
        c: the candidate, whose snapshot holds the registered worktrees.
        tree: its worktree.

    Returns:
        What locks another worktree of the repository that lies inside this
        one, else None.
    """
    base, claims = c.snapshot[4]
    for git_file, entries in claims.items():
        place = os.path.dirname(git_file)
        mark = os.path.join(base, entries[0], "locked")
        if place == tree.path or not _inside(place, tree.path):
            continue
        if os.path.lexists(mark):
            with open(mark, encoding="utf-8", errors="replace") as fh:
                held = _lock_skip(fh.read().strip(), c.repo.host_ns)
            if held:
                return visible(f"{held}, of the worktree {place} in it")
    return None


def _tree_skip(c: Candidate, tree: Worktree) -> str | None:
    if tree.main:
        return "checked out in main worktree"
    if c.repo.scope == "local":
        return f"checked out in worktree {tree.path}"
    if not c.checkout:
        return "worktree checkout missing"
    if c.repo.containers is None:
        return DOCKER_UNAVAILABLE
    return (
        _shared_skip(c)
        or _running_skip(c)
        or _lock_skip(tree.locked, c.repo.host_ns)
        or _locked_below(c, tree)
        or _operation_skip(c, tree)
    )


def _pull_skip(repo: Repo, branch: str | None) -> str | None:
    if branch in repo.forge.open_heads:
        return f"open-pr #{repo.forge.open_heads[branch]}"
    if branch in repo.forge.open_bases:
        return f"open-pr #{repo.forge.open_bases[branch]} goes into it"
    return None


def _skip(c: Candidate) -> str | None:
    pull = _pull_skip(c.repo, c.item.branch)
    if pull:
        return pull
    forge = _forge_skip(c.repo, c.item, c.tree)
    if c.tree is None:
        return forge
    return _tree_skip(c, c.tree) or _busy(c.snapshot[2], c.tree.path) or forge


def _age_skip(repo: Repo, item: Item) -> None:
    if (
        item.skip in (None, FORGE_UNAVAILABLE)
        and repo.min_age is not None
        and item.last_activity
        and (time.time() - item.last_activity) / 3600 < repo.min_age
    ):
        item.skip = f"younger than {repo.min_age:g} h"


def _ignored_loss(repo: Repo, tree: str) -> tuple[list[str], str | None]:
    """
    Args:
        repo: the planned repository; its hook pins name what may go.
        tree: the root of a worktree about to be removed.

    Returns:
        The ignored paths nothing brings back and the words for them, or no
        path and why nobody can tell; None for the words when there is none.
    """
    try:
        found = losses.ignored(tree, repo.hooks.get(DISPOSABLE, []))
    except (GitRunError, UnicodeDecodeError) as exc:
        return [], f"{IGNORED_UNREADABLE}: {_describe(exc)}"
    if not found:
        return [], None
    more = f", and {len(found) - 1} more" if len(found) > 1 else ""
    names = [loss.name for loss in found if loss.name]
    return names, f"ignored {found[0].text}{more}"


def new_loss(repo: Repo, item: Item) -> str | None:
    """
    Args:
        repo: the planned repository.
        item: an item whose clean-up hook has just run.

    Returns:
        The mount or ignored file of its worktree that would be lost and that
        the plan did not name, else None.
    """
    mounted = _said(losses.mounted(item.worktree))
    loss = mounted or _ignored_loss(repo, item.worktree)[1]
    return loss if loss and loss not in item.reason else None


def _submodule_loss(item: Item) -> str | None:
    if SUBMODULES in item.reason:
        return None
    try:
        git_dir = _git(["rev-parse", "--absolute-git-dir"], item.worktree)
    except GitRunError as exc:
        return f"{STATUS_FAILED}: {_describe(exc)}"
    return _said(losses.submodule_history(git_dir))


def _loss_skip(repo: Repo, item: Item, checkouts: list[str]) -> None:
    """
    Args:
        repo: the scanned repository; its hook pins also name the ignored
            paths that may go.
        item: the classified item, changed in place. A mount in its worktree
            skips it, and nothing below is read. When the worktree holds
            ignored files nothing brings back or the history of a removed
            submodule, it is skipped, also over the forge skip that risk gc
            accepts, or under scope `purge`, which asks for each item, says so
            in its reason and adds those files to its changes.
        checkouts: the untracked directories of its worktree that git takes
            for a repository of their own.
    """
    if "worktree" not in item.actions or item.skip not in (None, FORGE_UNAVAILABLE):
        return
    mounted = _said(losses.mounted(item.worktree))
    if mounted:
        item.skip = mounted
        return
    names, ignored = _ignored_loss(repo, item.worktree)
    loss = "; ".join(filter(None, [ignored, _submodule_loss(item)]))
    if repo.scope != "purge":
        item.skip = loss or item.skip
        return
    named = [visible(f"{path} {losses.A_CHECKOUT}") for path in checkouts]
    item.reason = "; ".join(filter(None, [item.reason, *named, loss]))
    if names:
        item.changes = f"{item.changes}-{digest(item.worktree, names)}"
