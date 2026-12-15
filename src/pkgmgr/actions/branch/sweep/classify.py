from __future__ import annotations

import os
import time
from dataclasses import dataclass
from functools import cache

from pkgmgr.actions.worktree.hooks import FINI_HOOK
from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.git.run import END_OF_OPTIONS

from ..held import foreign_hold, holds_or_error
from . import probes
from .model import (
    FORGE_UNAVAILABLE,
    LOCK_PID,
    NOT_LINKED,
    Item,
    Repo,
    Snapshot,
    Worktree,
)
from .probes import _busy, _describe, _du_bytes, _git, _inside
from .worktrees import (
    _linked_meta,
    _read_worktree,
    _refs,
    _registrations,
    _worktrees,
)

NO_TRACKING = (None, None, None, False)


@dataclass(frozen=True)
class Candidate:
    repo: Repo
    item: Item
    tree: Worktree | None
    checkout: bool
    snapshot: Snapshot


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


def _is_ancestor(sha: str, ref: str, repo_root: str) -> bool:
    try:
        _git(["merge-base", "--is-ancestor", END_OF_OPTIONS, sha, ref], repo_root)
    except GitRunError as exc:
        if exc.returncode == 1:
            return False
        raise
    return True


def _in_line(repo: Repo, sha: str) -> str | None:
    for line, (tip, first_parent) in repo.lines.items():
        if sha == tip:
            continue
        if sha in first_parent or _is_ancestor(sha, line, repo.repo):
            return line
    return None


def _merged_by(repo: Repo, sha: str) -> str | None:
    if sha not in repo.first_parent and _is_ancestor(sha, repo.default, repo.repo):
        return "ancestor"
    line = _in_line(repo, sha)
    if line:
        return f"line:{line}"
    if _patch_merged(repo, sha):
        return "patch"
    number = repo.forge.merged_heads.get(sha)
    return f"pr#{number}" if number else None


def _patch_merged(repo: Repo, sha: str) -> bool:
    cherry = _git(["cherry", END_OF_OPTIONS, repo.default, sha], repo.repo).splitlines()
    if not cherry or any(not line.startswith("- ") for line in cherry):
        return False
    outside = set(
        _git(["rev-list", END_OF_OPTIONS, f"{repo.default}..{sha}"], repo.repo).split()
    )
    return outside == {line[2:] for line in cherry}


def _last_activity(
    repo: Repo, shas: list[str], tree: Worktree | None, changed: list[str]
) -> int:
    stamps = [int(_git(["log", "-1", "--format=%ct", sha], repo.repo)) for sha in shas]
    if tree and os.path.isfile(os.path.join(tree.path, ".git")):
        with open(os.path.join(tree.path, ".git"), encoding="utf-8") as fh:
            index = os.path.join(fh.read().strip().removeprefix("gitdir: "), "index")
        if os.path.isfile(index):
            stamps.append(int(os.path.getmtime(index)))
        for path in changed:
            try:
                stamps.append(int(os.lstat(os.path.join(tree.path, path)).st_mtime))
            except OSError:
                continue
    return max(stamps)


def _forge_skip(repo: Repo, item: Item, tree: Worktree | None) -> str | None:
    """
    Args:
        repo: the planned repository with its forge facts.
        item: the classified item.
        tree: the worktree holding its branch, or None.

    Returns:
        FORGE_UNAVAILABLE when the forge was not read, except for a branch that
        no worktree holds, without upstream and remote branch, merged into the
        default by ancestry; None otherwise.
    """
    if not repo.forge.unavailable:
        return None
    local = tree is None and item.upstream is None and not item.remotes
    return None if local and item.merged_by == "ancestor" else FORGE_UNAVAILABLE


def _shared_skip(repo: Repo, item: Item, tree: Worktree) -> str | None:
    shared = sorted(
        {
            c.project
            for c in repo.containers
            if c.project in item.compose_projects
            and not _inside(c.working_dir, tree.path)
        }
    )
    if not shared:
        return None
    return (
        f"compose project {', '.join(shared)} also has containers outside the worktree"
    )


def _tree_skip(repo: Repo, item: Item, tree: Worktree, checkout: bool) -> str | None:
    if tree.main:
        return "checked out in main worktree"
    if repo.scope == "local":
        return f"checked out in worktree {tree.path}"
    if not checkout:
        return "worktree checkout missing"
    if repo.containers is None:
        return "docker unavailable"
    return _shared_skip(repo, item, tree) or _lock_skip(tree.locked, repo.host_ns)


def _skip(
    repo: Repo,
    item: Item,
    tree: Worktree | None,
    checkout: bool,
    cwds: dict[int, str],
) -> str | None:
    number = repo.forge.open_heads.get(item.branch) if item.branch else None
    if number:
        return f"open-pr #{number}"
    forge = _forge_skip(repo, item, tree)
    if tree is None:
        return forge
    return _tree_skip(repo, item, tree, checkout) or _busy(cwds, tree.path) or forge


def _tracking(
    tracking: dict[str, tuple[str | None, int | None, int | None, bool]],
    branch: str | None,
) -> tuple[str | None, int | None, int | None, bool]:
    if branch in tracking:
        return tracking[branch]
    return NO_TRACKING


def _new_item(branch: str | None, tree: Worktree | None, snapshot: Snapshot) -> Item:
    local, remote, _, tracking = snapshot[:4]
    upstream, ahead, behind, gone = _tracking(tracking, branch)
    return Item(
        branch=branch,
        worktree=tree.path if tree else None,
        head=tree.head if tree else None,
        detached=tree is not None and branch is None,
        locked=tree.locked if tree else None,
        upstream=upstream,
        ahead=ahead,
        behind=behind,
        gone=gone,
        local_sha=local.get(branch) if branch else None,
        remotes=dict(remote.get(branch, {})) if branch else {},
    )


def _compose(c: Candidate) -> None:
    if c.tree and c.repo.containers:
        mine = [x for x in c.repo.containers if _inside(x.working_dir, c.tree.path)]
        c.item.compose_projects = sorted({x.project for x in mine})
        c.item.images = sorted({x.image for x in mine})


def _verdicts(c: Candidate) -> dict[str, str | None]:
    shas = [c.item.local_sha, *c.item.remotes.values(), c.tree.head if c.tree else None]
    return {sha: _merged_by(c.repo, sha) for sha in dict.fromkeys(shas) if sha}


def _count_unpushed(c: Candidate, unmerged: list[str]) -> None:
    head = c.tree.head if c.checkout else c.item.local_sha
    if not (unmerged and head):
        return
    tips = {sha for shas in c.snapshot[1].values() for sha in shas.values()}
    c.item.unpushed = (
        0
        if head in tips
        else int(_git(["rev-list", "--count", head, "--not", "--remotes"], c.repo.repo))
    )


def _settle_unmerged(repo: Repo, item: Item, sha: str) -> None:
    own = int(
        _git(
            ["rev-list", "--count", END_OF_OPTIONS, f"{repo.default}..{sha}"],
            repo.repo,
        )
    )
    item.state = "unmerged"
    item.reason = (
        f"unmerged: {own} commits not in {repo.default}" if own else "no own commits"
    )


def _settle_merged(repo: Repo, item: Item, verdicts: dict[str, str | None]) -> None:
    item.state = "merged-clean"
    item.merged_by = next(
        (verdict for verdict in verdicts.values() if verdict != "ancestor"),
        "ancestor",
    )
    item.merged_into = (
        item.merged_by.removeprefix("line:")
        if item.merged_by.startswith("line:")
        else repo.default
    )
    item.reason = f"merged by {item.merged_by}"


def _settle(
    c: Candidate,
    dirty: int,
    unread: str | None,
    unmerged: list[str],
    verdicts: dict[str, str | None],
) -> None:
    if unread:
        c.item.state, c.item.reason = "dirty", unread
    elif dirty > 0:
        c.item.state, c.item.reason = "dirty", f"dirty: {dirty} paths"
    elif unmerged:
        _settle_unmerged(c.repo, c.item, unmerged[0])
    else:
        _settle_merged(c.repo, c.item, verdicts)


class MergeCheckError(GitRunError):
    pass


def _merge_facts(c: Candidate, dirty: int, unread: str | None) -> dict[str, str | None]:
    """
    Args:
        c: the candidate being built; merged, unpushed, state and reason are
            set on its item.
        dirty: its dirty path count, negative when the worktree was not read.
        unread: why its worktree could not be read, else None.

    Returns:
        The verdict per tip.

    Raises:
        MergeCheckError: a merge or count query failed or timed out.
    """
    try:
        verdicts = _verdicts(c)
        unmerged = [sha for sha, verdict in verdicts.items() if verdict is None]
        c.item.merged = bool(verdicts) and not unmerged
        _count_unpushed(c, unmerged)
        _settle(c, dirty, unread, unmerged, verdicts)
    except GitRunError as exc:
        raise MergeCheckError(_describe(exc)) from exc
    return verdicts


def _measure(c: Candidate, verdicts: dict[str, str | None], changed: list[str]) -> None:
    repo, tree = c.repo, c.tree
    if repo.sizes and c.checkout and not tree.main:
        c.item.size_bytes = _du_bytes(tree.path)
    if verdicts and (repo.activity or repo.min_age is not None):
        c.item.last_activity = _last_activity(
            repo, list(verdicts), tree if c.checkout else None, changed
        )


def _age_skip(repo: Repo, item: Item) -> None:
    if (
        item.skip in (None, FORGE_UNAVAILABLE)
        and repo.min_age is not None
        and item.last_activity
        and (time.time() - item.last_activity) / 3600 < repo.min_age
    ):
        item.skip = f"younger than {repo.min_age:g} h"


def _build(
    repo: Repo,
    branch: str | None,
    tree: Worktree | None,
    snapshot: Snapshot,
) -> Item:
    item = _new_item(branch, tree, snapshot)
    checkout = tree is not None and not tree.prunable and os.path.isdir(tree.path)
    dirty, unread, changed = _read_worktree(item, checkout)
    item.dirty = max(dirty, 0)
    if branch in repo.protected:
        item.state, item.reason = "protected", "default or protected branch"
        return item

    c = Candidate(repo, item, tree, checkout, snapshot)
    _compose(c)
    verdicts = _merge_facts(c, dirty, unread)
    _measure(c, verdicts, changed)
    item.skip = _skip(repo, item, tree, checkout, snapshot[2])
    _age_skip(repo, item)
    item.actions = _actions(c, dirty)
    if repo.unsafe:
        item.actions = [a for a in item.actions if not a.startswith("remote-branch:")]
    return item


def _unlinked(c: Candidate) -> bool:
    return (
        c.tree is not None
        and c.checkout
        and not c.tree.main
        and _linked_meta(c.snapshot[4], c.tree.path) is None
    )


def _tree_part(c: Candidate) -> list[str]:
    if c.tree is None:
        return []
    part = [f"hook:{FINI_HOOK}"] if c.checkout and FINI_HOOK in c.repo.hooks else []
    for project in c.item.compose_projects:
        part += [f"compose-down:{project}", f"images:{project}"]
    return [*part, "worktree"]


def _tree_ok(c: Candidate, dirty: int) -> bool:
    return (
        c.tree is not None
        and not c.tree.main
        and dirty == 0
        and (c.item.merged or c.item.unpushed == 0)
    )


def _purge_scope(
    c: Candidate, tree_part: list[str], branch_part: list[str], tree_ok: bool
) -> list[str]:
    return tree_part + branch_part


def _worktree_scope(
    c: Candidate, tree_part: list[str], branch_part: list[str], tree_ok: bool
) -> list[str]:
    return tree_part if tree_ok else []


def _branch_scope(
    c: Candidate, tree_part: list[str], branch_part: list[str], tree_ok: bool
) -> list[str]:
    branch_ok = c.item.state == "merged-clean"
    if branch_ok and c.tree is not None and c.item.skip is None:
        c.item.skip = f"checked out in worktree {c.tree.path}"
    return branch_part if branch_ok and c.tree is None else []


def _all_scope(
    c: Candidate, tree_part: list[str], branch_part: list[str], tree_ok: bool
) -> list[str]:
    actions = tree_part if tree_ok else []
    if c.item.state == "merged-clean" and (c.tree is None or tree_ok):
        actions += branch_part
    return actions


SCOPE_ACTIONS = {
    "purge": _purge_scope,
    "worktree": _worktree_scope,
    "branch": _branch_scope,
    "all": _all_scope,
}


def _actions(c: Candidate, dirty: int) -> list[str]:
    if c.repo.scope == "local":
        return _local_actions(c)
    if _unlinked(c):
        c.item.skip = NOT_LINKED
        return []
    tree_part = _tree_part(c)
    branch_part = ["local-branch"] if c.item.local_sha else []
    branch_part += [f"remote-branch:{name}" for name in c.item.remotes]
    tree_ok = _tree_ok(c, dirty)
    return _unheld(c, SCOPE_ACTIONS[c.repo.scope](c, tree_part, branch_part, tree_ok))


def _unheld(c: Candidate, actions: list[str]) -> list[str]:
    """
    Args:
        c: the classified candidate.
        actions: its planned actions.

    Returns:
        The actions, or none when they delete the local branch that
        foreign_hold finds held beyond the item's own linked worktree; that
        reason becomes the item's skip unless it has one.
    """
    if "local-branch" not in actions:
        return actions
    meta = _linked_meta(c.snapshot[4], c.tree.path) if c.tree else None
    hold = foreign_hold(_branch_holds(c), meta)
    if hold is None:
        return actions
    c.item.skip = c.item.skip or hold
    return []


def _branch_holds(c: Candidate) -> list[str]:
    """
    Args:
        c: the classified candidate.

    Returns:
        What holds its branch, as _holds reads it; outside scope `local`,
        when git or a state file cannot be read, why, as the only hold.

    Raises:
        GitBaseError, OSError, ValueError: under scope `local`, which refuses
            the repository then.
    """
    holds = c.snapshot[5]()
    if isinstance(holds, Exception):
        if c.repo.scope == "local":
            raise holds
        return [f"holds unreadable: {_describe(holds)}"]
    return holds.get(c.item.branch) or []


def _local_actions(c: Candidate) -> list[str]:
    item = c.item
    if item.state != "merged-clean" or not item.local_sha or c.tree is not None:
        return []
    if not _unheld(c, ["local-branch"]):
        return []
    return _ancestor_action(c.repo, item)


def _ancestor_action(repo: Repo, item: Item) -> list[str]:
    targets = [repo.default, *repo.lines]
    try:
        ancestor = any(_is_ancestor(item.local_sha, ref, repo.repo) for ref in targets)
    except GitRunError as exc:
        raise MergeCheckError(_describe(exc)) from exc
    if ancestor:
        return ["local-branch"]
    item.skip = item.skip or (
        f"merged by {item.merged_by}, tip is no ancestor of {', '.join(targets)}"
    )
    return []


def _snapshot(repo: Repo) -> tuple[list[Worktree], Snapshot]:
    local, remote, tracking = _refs(repo.repo, repo.remotes)
    cwds = probes._process_cwds() if repo.host_ns else {}
    return _worktrees(repo.repo), (
        local,
        remote,
        cwds,
        tracking,
        _registrations(repo.repo),
        cache(lambda: holds_or_error(repo.repo)),
    )
