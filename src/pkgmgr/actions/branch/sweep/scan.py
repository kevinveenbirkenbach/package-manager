from __future__ import annotations

import os
from dataclasses import replace

from .classify import (
    Candidate,
    MergeCheckError,
    _actions,
    _age_skip,
    _compose,
    _measure,
    _merge_facts,
    _new_item,
    _skip,
    _snapshot,
)
from .model import FORGE_UNAVAILABLE, Item, Repo, Snapshot, Worktree
from .worktrees import _read_worktree, _stale

FETCH_FAILED = "fetch failed: the merge verdict may rest on stale remote refs"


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
    if branch in repo.protected:
        item.state, item.reason = "protected", "default or protected branch"
        return item

    c = Candidate(repo, item, tree, checkout, snapshot)
    _compose(c)
    observed = replace(item)
    try:
        verdicts = _merge_facts(c, dirty, unread)
        _measure(c, verdicts, changed)
        item.skip = _skip(repo, item, tree, checkout, snapshot[2])
        _age_skip(repo, item)
        item.actions = _actions(c, dirty)
    except MergeCheckError as exc:
        exc.observed = observed
        raise
    _restrict(repo, item)
    return item


def _restrict(repo: Repo, item: Item) -> None:
    """
    Args:
        repo: the scanned repository; its unsafe config drops remote deletes,
            its failed fetch skips every delete, also over the forge skip
            that risk gc accepts.
        item: the classified item, changed in place.
    """
    if repo.unsafe:
        item.actions = [a for a in item.actions if not a.startswith("remote-branch:")]
    if repo.fetch_failed and item.actions and item.skip in (None, FORGE_UNAVAILABLE):
        item.skip = FETCH_FAILED


def _items(repo: Repo) -> list[Item]:
    trees, snapshot = _snapshot(repo)
    local, remote, *_ = snapshot

    def _scanned(branch: str | None, tree: Worktree | None) -> Item:
        try:
            return _build(repo, branch, tree, snapshot)
        except MergeCheckError as exc:
            item = exc.observed or _new_item(branch, tree, snapshot)
            item.state = "unmerged"
            item.reason = item.skip = f"merge check failed: {exc}"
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
    return items + _stale(repo.repo)
