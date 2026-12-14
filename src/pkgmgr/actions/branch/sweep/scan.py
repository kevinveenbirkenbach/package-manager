from __future__ import annotations

from .classify import MergeCheckError, _build, _new_item, _snapshot
from .model import Item, Repo, Snapshot, Worktree
from .worktrees import _stale


def _scanned(
    repo: Repo, branch: str | None, tree: Worktree | None, snapshot: Snapshot
) -> Item:
    """
    Args:
        repo: the scanned repository.
        branch: the branch to classify, or None for a detached worktree.
        tree: the worktree holding it, or None.
        snapshot: the refs, cwds and worktree facts read once per scan.

    Returns:
        The classified item; when its merge check fails, an unmerged item
        skipped with that reason, so the scan goes on.
    """
    try:
        return _build(repo, branch, tree, snapshot)
    except MergeCheckError as exc:
        item = _new_item(branch, tree, snapshot)
        item.state = "unmerged"
        item.reason = item.skip = f"merge check failed: {exc}"
        return item


def _items(repo: Repo) -> list[Item]:
    trees, snapshot = _snapshot(repo)
    local, remote, *_ = snapshot
    by_branch = {t.branch: t for t in trees if t.branch}
    names = {
        "worktree": set(by_branch),
        "local": set(local) | set(by_branch),
    }.get(repo.scope, set(local) | set(remote) | set(by_branch))
    items = [
        _scanned(repo, name, by_branch.get(name), snapshot) for name in sorted(names)
    ]
    if repo.scope == "local":
        return items
    items += [
        _scanned(repo, None, tree, snapshot)
        for tree in trees
        if tree.branch is None and not tree.main
    ]
    return items + _stale(repo.repo)
