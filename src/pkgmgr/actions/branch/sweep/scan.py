from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextvars import copy_context
from dataclasses import replace
from typing import TypeVar

from pkgmgr.actions.worktree.hooks import FINI_HOOK, defined_in
from pkgmgr.core.git.errors import GitBaseError

from .changes import digest
from .classify import (
    MergeCheckError,
    _actions,
    _cherry,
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
from .probes import (
    ANY_REMOTE,
    COMMITS_PER_TIP,
    NO_ANSWERS,
    NO_HISTORY,
    Answers,
    History,
    PlannedRepo,
    _commit,
    _git,
    changed_paths,
    read_history,
)
from .worktrees import _read_worktree, _stale

BULK_FROM = 8
CHERRY_JOBS = 4
Bulk = TypeVar("Bulk")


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
    seen = [tree.path] if unread and repo.scope == "purge" else changed
    item.changes = digest(tree.path, seen) if seen else None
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
    _loss_skip(repo, item, [path[:-1] for path in changed if path.endswith("/")])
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


def _tips_to_check(
    repo: Repo, pairs: list[tuple[str | None, Worktree | None]], snapshot: Snapshot
) -> list[str]:
    """
    Args:
        repo: the scanned repository.
        pairs: the branches and worktrees to classify.
        snapshot: the refs read once per scan.

    Returns:
        The tips whose merge is checked.
    """
    local, remote = snapshot[:2]
    shas: dict[str | None, None] = {}
    for branch, tree in pairs:
        if _protection(repo, branch) is None:
            tips = [local.get(branch), *remote.get(branch, {}).values()]
            shas |= dict.fromkeys([*tips, tree.head if tree else None])
    return [sha for sha in shas if sha]


def _unlike(repo: Repo, history: History, target: str, tips: list[str]) -> set[str]:
    """
    Args:
        repo: the scanned repository.
        history: the commits behind the tips and the default.
        target: the commit of the default.
        tips: tips the default does not hold.

    Returns:
        The tips that patch ids cannot find in the default: they have a merge,
        or a commit that changes other paths than every commit only the
        default has. `git cherry` still decides about the others, also about
        those whose commits only git can tell.
    """
    if not tips:
        return set()
    group = sum(history.bits[base] for base in (repo.default, *tips))
    apart = [c for c, held in history.reach.items() if held & group not in (0, group)]
    single = sorted(c for c in apart if len(history.parents[c]) < 2)
    paths = changed_paths(repo.repo, single)

    def _may_match(tip: str) -> bool:
        own = history.beyond(tip, repo.default)
        theirs = history.beyond(target, tip)
        if own is None or theirs is None:
            return True
        there = {paths[commit] for commit in theirs if commit in paths}
        return all(paths.get(commit) in there for commit in own)

    return {tip for tip in tips if not _may_match(tip)}


def _cherries(repo: Repo, tips: list[str]) -> dict[str, Future[str]]:
    """
    Args:
        repo: the scanned repository.
        tips: the tips to look for in the default by patch id.

    Returns:
        The finished `git cherry` call of each tip with its output or error,
        CHERRY_JOBS at a time. Each runs in a copy of this context, without
        which a thread would lose strict_env.
    """
    pool = ThreadPoolExecutor(max_workers=CHERRY_JOBS)
    try:
        calls = {
            tip: pool.submit(copy_context().run, _cherry, repo, tip) for tip in tips
        }
        wait(calls.values())
    finally:
        pool.shutdown(cancel_futures=True)
    return calls


def _in_bulk(tips: list[str], read: Callable[[], Bulk], single: Bulk) -> Bulk:
    """
    Args:
        tips: the tips to ask about.
        read: reads what answers for all of them.
        single: what stands for asking git about each tip alone.

    Returns:
        What read gives; single for a few tips, which git answers faster one
        by one, and where git fails, so that only the tip it fails on is kept.
    """
    if len(tips) < BULK_FROM:
        return single
    try:
        return read()
    except (GitBaseError, OSError, ValueError):
        return single


def ref_history(repo_root: str, ref: str, tips: list[str]) -> History:
    """
    Args:
        repo_root: main worktree root of the repository.
        ref: the ref to look for the tips in.
        tips: commits.

    Returns:
        A history that tells which tips ref holds; NO_HISTORY for a few tips,
        for a long history and where git fails, so that git is asked about
        each tip alone.
    """

    def _read() -> History:
        return read_history(repo_root, {ref: [_commit(repo_root, ref)]}, tips)

    return _in_bulk(tips, _read, NO_HISTORY)


def _read_answers(repo: Repo, tips: list[str]) -> Answers:
    """
    Args:
        repo: the scanned repository.
        tips: the tips whose merge is checked.

    Returns:
        What one read answers for all tips; NO_ANSWERS when the default alone
        is longer than read_history reads.

    Raises:
        GitBaseError: when git cannot read a commit.
    """
    if len(repo.first_parent) > COMMITS_PER_TIP * len(tips):
        return NO_ANSWERS
    target = _commit(repo.repo, repo.default)
    refs = ["for-each-ref", "--format=%(objectname)", "refs/remotes"]
    bases = {
        repo.default: [target],
        **{line: [tip] for line, (tip, _) in repo.lines.items()},
        ANY_REMOTE: _git(refs, repo.repo).split(),
    }
    history = read_history(repo.repo, bases, tips)
    lines = [repo.default, *repo.lines]
    loose = [t for t in tips if all(history.holds(x, t) is False for x in lines)]
    unlike = _unlike(repo, history, target, loose)
    cherries = _cherries(repo, [tip for tip in loose if tip not in unlike])
    return Answers(history, unlike, cherries)


def _planned(repo: Repo, tips: list[str]) -> PlannedRepo:
    planned = PlannedRepo(**vars(repo))
    planned.answers = _in_bulk(tips, lambda: _read_answers(repo, tips), NO_ANSWERS)
    return planned


def _pairs(
    scope: str, trees: list[Worktree], snapshot: Snapshot
) -> list[tuple[str | None, Worktree | None]]:
    """
    Args:
        scope: one of SCOPES.
        trees: the worktrees.
        snapshot: the refs read once per scan.

    Returns:
        Each branch the scope covers with the worktree holding it, by name,
        then outside scope `local` the detached worktrees.
    """
    local, remote, *_ = snapshot
    by_branch = {t.branch: t for t in trees if t.branch}
    names = {
        "worktree": set(by_branch),
        "local": set(local) | set(by_branch),
    }.get(scope, set(local) | set(remote) | set(by_branch))
    pairs = [(name, by_branch.get(name)) for name in sorted(names)]
    if scope == "local":
        return pairs
    return pairs + [(None, t) for t in trees if t.branch is None and not t.main]


def _items(repo: Repo) -> list[Item]:
    trees, snapshot = _snapshot(repo)
    pairs = _pairs(repo.scope, trees, snapshot)
    planned = _planned(repo, _tips_to_check(repo, pairs, snapshot))

    def _scanned(branch: str | None, tree: Worktree | None) -> Item:
        try:
            return _build(planned, branch, tree, snapshot)
        except MergeCheckError as exc:
            item = exc.observed or _new_item(branch, tree, snapshot)
            item.state = "unmerged"
            item.reason = item.skip = f"{MERGE_CHECK_FAILED}: {exc}"
            return item

    items = [_scanned(branch, tree) for branch, tree in pairs]
    if repo.scope == "local":
        return items
    _note_unpinned_hook(repo, items)
    return items + _stale(repo.repo)
