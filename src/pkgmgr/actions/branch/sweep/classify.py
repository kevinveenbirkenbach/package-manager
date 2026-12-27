from __future__ import annotations

import os
from functools import cache

from pkgmgr.actions.worktree.hooks import FINI_HOOK
from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.git.run import END_OF_OPTIONS

from ..held import foreign_hold, holds_or_error
from . import probes
from .holds.stacks import _stack_part
from .model import (
    HOLDS_UNREADABLE,
    NOT_LINKED,
    REMOTE_BRANCH,
    Candidate,
    Item,
    Repo,
    Snapshot,
    Tracking,
    Worktree,
)
from .probes import ANY_REMOTE, _answers, _describe, _du_bytes, _git
from .worktrees import (
    SUBMODULES,
    _linked_meta,
    _refs,
    _registrations,
    _worktrees,
)

NO_TRACKING = (None, None, None, False)


def _held_by(repo: Repo, sha: str, ref: str) -> bool:
    known = _answers(repo).history.holds(ref, sha)
    return _is_ancestor(sha, ref, repo.repo) if known is None else known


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
        if sha in first_parent or _held_by(repo, sha, line):
            return line
    return None


def _merged_by(repo: Repo, sha: str) -> str | None:
    if sha not in repo.first_parent and _held_by(repo, sha, repo.default):
        return "ancestor"
    line = _in_line(repo, sha)
    if line:
        return f"line:{line}"
    if _patch_merged(repo, sha):
        return "patch"
    merged = repo.forge.merged_heads.get(sha, {})
    number = next((merged[base] for base in merged if base in repo.bases), None)
    return f"pr#{number}" if number else None


def _cherry(repo: Repo, sha: str) -> str:
    return _git(["cherry", END_OF_OPTIONS, repo.default, sha], repo.repo)


def _patch_merged(repo: Repo, sha: str) -> bool:
    answers = _answers(repo)
    outside = answers.history.beyond(sha, repo.default)
    if sha in answers.unlike or outside == set():
        return False
    call = answers.cherries.get(sha)
    cherry = (call.result() if call else _cherry(repo, sha)).splitlines()
    if {line[:2] for line in cherry} != {"- "}:
        return False
    return (outside or _outside(repo, sha)) == {line[2:] for line in cherry}


def _outside(repo: Repo, sha: str) -> set[str]:
    span = f"{repo.default}..{sha}"
    return set(_git(["rev-list", END_OF_OPTIONS, span], repo.repo).split())


def _last_activity(
    repo: Repo, shas: list[str], tree: Worktree | None, changed: list[str]
) -> int:
    dates = _answers(repo).history.dates
    stamps = [
        dates.get(sha) or int(_git(["log", "-1", "--format=%ct", sha], repo.repo))
        for sha in shas
    ]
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


def _tracking(tracking: dict[str, Tracking], branch: str | None) -> Tracking:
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


def _verdicts(c: Candidate) -> dict[str, str | None]:
    shas = [c.item.local_sha, *c.item.remotes.values(), c.tree.head if c.tree else None]
    return {sha: _merged_by(c.repo, sha) for sha in dict.fromkeys(shas) if sha}


def _count_unpushed(c: Candidate, unmerged: list[str]) -> None:
    head = c.tree.head if c.checkout else c.item.local_sha
    if not (unmerged and head):
        return
    tips = {sha for shas in c.snapshot[1].values() for sha in shas.values()}
    if head in tips:
        c.item.unpushed = 0
        return
    known = _answers(c.repo).history.count([head], ANY_REMOTE)
    args = ["rev-list", "--count", head, "--not", "--remotes"]
    c.item.unpushed = int(_git(args, c.repo.repo)) if known is None else known


def _unmerged_reason(repo: Repo, tips: list[str]) -> str:
    own = _answers(repo).history.count(tips, repo.default)
    if own is None:
        args = ["rev-list", "--count", END_OF_OPTIONS, *tips, f"^{repo.default}"]
        own = int(_git(args, repo.repo))
    return f"unmerged: {own} commits not in {repo.default}" if own else "no own commits"


def _local_reason(repo: Repo, dirty: int, unread: str | None) -> str:
    if unread and repo.scope == "purge":
        named = f"{SUBMODULES}; commits and changes only they hold go too"
        return unread.replace(SUBMODULES, named)
    return unread or (f"dirty: {dirty} paths" if dirty else "")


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
    c: Candidate, local: str, unmerged: list[str], verdicts: dict[str, str | None]
) -> None:
    """
    Args:
        c: the candidate; its item gets state and reason. Under scope `purge`,
            whose question shows the reason, it names the commits of a dirty
            worktree as well.
        local: what is wrong with the worktree itself, else "".
        unmerged: its tips without evidence of a merge.
        verdicts: the verdict per tip.
    """
    if not local and not unmerged:
        _settle_merged(c.repo, c.item, verdicts)
        return
    reasons = [local] if local else []
    if unmerged and (not local or c.repo.scope == "purge"):
        named = c.repo.forge.unrelated(unmerged, c.repo.bases)
        reasons.append(_unmerged_reason(c.repo, unmerged) + named)
    c.item.state = "dirty" if local else "unmerged"
    c.item.reason = "; ".join(reasons)


class MergeCheckError(GitRunError):
    observed: Item | None = None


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
        _settle(c, _local_reason(c.repo, dirty, unread), unmerged, verdicts)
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
    return [*part, *_stack_part(c), "worktree"]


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
    branch_part += [f"{REMOTE_BRANCH}{name}" for name in c.item.remotes]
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
        return [f"{HOLDS_UNREADABLE}: {_describe(holds)}"]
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
        ancestor = any(_held_by(repo, item.local_sha, ref) for ref in targets)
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
