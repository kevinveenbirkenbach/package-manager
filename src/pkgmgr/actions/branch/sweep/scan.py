from __future__ import annotations

import os
from dataclasses import replace

from pkgmgr.actions.worktree.hooks import FINI_HOOK, defined_in

from .changes import digest
from .classify import (
    MergeCheckError,
    _actions,
    _measure,
    _merge_facts,
    _new_item,
    _snapshot,
)
from .holds.skips import _age_skip, _loss_skip, _skip
from .holds.stacks import _compose
from .model import (
    ARCHIVE,
    FETCH_FAILED,
    FORGE_UNAVAILABLE,
    MERGE_CHECK_FAILED,
    REMOTE_BRANCH,
    Candidate,
    Item,
    Repo,
    Snapshot,
    Worktree,
)
from .worktrees import _read_worktree, _stale


def _protection(repo: Repo, branch: str | None) -> str | None:
    if branch in repo.protected:
        return "default or protected branch"
    if branch and branch.startswith(ARCHIVE):
        return "archived branch"
    return None


def _build(
    repo: Repo, branch: str | None, tree: Worktree | None, snapshot: Snapshot
) -> Item:
    """
    Args:
        repo: the scanned repository.
        branch: the branch to classify, or None for a detached worktree.
        tree: the worktree holding it, or None.
        snapshot: the refs, cwds and worktree facts read once per scan.

    Returns:
        The classified item.

    Raises:
        MergeCheckError: its merge check failed; observed holds the item with
            the worktree facts read before it.
    """
    item = _new_item(branch, tree, snapshot)
    checkout = tree is not None and not tree.prunable and os.path.isdir(tree.path)
    dirty, unread, changed = _read_worktree(item, checkout)
    item.dirty = max(dirty, 0)
    item.changes = digest(tree.path, changed) if changed else None
    protection = _protection(repo, branch)
    if protection:
        item.state, item.reason = "protected", protection
        return item

    c = Candidate(repo, item, tree, checkout, snapshot)
    _compose(c)
    observed = replace(item)
    try:
        verdicts = _merge_facts(c, dirty, unread)
        _measure(c, verdicts, changed)
        item.skip = _skip(c)
        _age_skip(repo, item)
        item.actions = _actions(c, dirty)
    except MergeCheckError as exc:
        exc.observed = observed
        raise
    _restrict(repo, item)
    _loss_skip(repo, item)
    return item


def _restrict(repo: Repo, item: Item) -> None:
    """
    Args:
        repo: the scanned repository; its kept remotes lose their remote
            deletes, its failed fetch skips every delete, also over the forge
            skip that risk gc accepts.
        item: the classified item, changed in place.
    """
    kept = {f"{REMOTE_BRANCH}{remote}" for remote in repo.kept_remotes}
    item.actions = [action for action in item.actions if action not in kept]
    if repo.fetch_failed and item.actions and item.skip in (None, FORGE_UNAVAILABLE):
        item.skip = FETCH_FAILED


def _note_unpinned_hook(repo: Repo, items: list[Item]) -> None:
    """
    Args:
        repo: the scanned repository; it gets a warning when a worktree about
            to be removed defines a FINI_HOOK target that nobody pinned.
        items: its classified items.
    """
    if FINI_HOOK in repo.hooks:
        return
    leaving = (i.worktree for i in items if i.eligible and "worktree" in i.actions)
    found = next(filter(None, (defined_in(tree, FINI_HOOK) for tree in leaving)), None)
    if found:
        repo.warnings.append(
            f"{FINI_HOOK} in {found} does not run: worktree_hooks in the pkgmgr "
            "config does not pin it"
        )


def _items(repo: Repo) -> list[Item]:
    trees, snapshot = _snapshot(repo)
    local, remote, *_ = snapshot

    def _scanned(branch: str | None, tree: Worktree | None) -> Item:
        try:
            return _build(repo, branch, tree, snapshot)
        except MergeCheckError as exc:
            item = exc.observed or _new_item(branch, tree, snapshot)
            item.state = "unmerged"
            item.reason = item.skip = f"{MERGE_CHECK_FAILED}: {exc}"
            return item

    by_branch = {t.branch: t for t in trees if t.branch}
    names = {
        "worktree": set(by_branch),
        "local": set(local) | set(by_branch),
    }.get(repo.scope, set(local) | set(remote) | set(by_branch))
    items = [_scanned(name, by_branch.get(name)) for name in sorted(names)]
    if repo.scope == "local":
        return items
    items += [
        _scanned(None, tree) for tree in trees if tree.branch is None and not tree.main
    ]
    _note_unpinned_hook(repo, items)
    return items + _stale(repo.repo)
