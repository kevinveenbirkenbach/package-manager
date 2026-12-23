from __future__ import annotations

from dataclasses import replace

from pkgmgr.actions.branch.gc import (
    FORGE_UNAVAILABLE,
    Item,
    Repo,
    _git,
    _rebuild,
    execute,
    prepare,
)
from pkgmgr.actions.worktree.hooks import FINI_HOOK

from .levels import HIGH, LOW, MEDIUM, item

LOCAL_PROOF = ("ancestor", "patch")
TREE_STEPS = (f"hook:{FINI_HOOK}", "worktree")


def _pushed(repo: Repo, head: str | None) -> bool:
    if not head:
        return False
    count = _git(["rev-list", "--count", head, "--not", "--remotes"], repo.repo)
    return count == "0"


def pr_state(repo: Repo, it: Item) -> str:
    """
    Args:
        repo: the planned repository with its forge facts.
        it: one of its items.

    Returns:
        unknown when the forge was not read, else open #N, merged #N or none.
    """
    if repo.forge.unavailable:
        return "unknown"
    number = repo.forge.open_heads.get(it.branch) if it.branch else None
    if number:
        return f"open #{number}"
    shas = [it.local_sha, it.head, *it.remotes.values()]
    heads = repo.forge.merged_heads
    merged = [number for sha in shas for number in heads.get(sha, {}).values()]
    return f"merged #{merged[0]}" if merged else "none"


def classify(repo: Repo, it: Item) -> tuple[str, str]:
    """
    Args:
        repo: the planned repository.
        it: one of its items, planned with scope `all` or `worktree`.

    Returns:
        The risk and why. Low only for a linked worktree merged into the
        default branch by ancestry or patch id, without staged, unstaged or
        untracked change, whose head is on a remote, without compose stack
        and with nothing but the forge's absence holding it.
    """
    return _state_verdict(it) or _tree_verdict(repo, it)


def _state_verdict(it: Item) -> tuple[str, str] | None:
    if it.state == "protected":
        return HIGH, it.reason
    if it.state == "stale":
        return MEDIUM, "stale worktree metadata"
    if it.state == "dirty":
        return HIGH, it.reason
    if it.worktree is None:
        if it.state == "merged-clean":
            return MEDIUM, f"merged branch ({it.reason}): branches are never low"
        return HIGH, it.reason
    if it.state != "merged-clean":
        if it.unpushed:
            return HIGH, f"{it.reason}; {it.unpushed} commits on no remote"
        return MEDIUM, it.reason
    return None


def _tree_verdict(repo: Repo, it: Item) -> tuple[str, str]:
    if it.merged_by not in LOCAL_PROOF or it.merged_into != repo.default:
        return MEDIUM, f"merged by {it.merged_by}, not locally into {repo.default}"
    if it.worktree_state != "clean" or any((it.staged, it.unstaged, it.untracked)):
        return HIGH, "worktree has changes"
    if it.compose_projects:
        return MEDIUM, f"compose stack {', '.join(it.compose_projects)}"
    if it.skip not in (None, FORGE_UNAVAILABLE):
        return MEDIUM, it.skip
    if "worktree" not in it.actions:
        return MEDIUM, "no worktree removal planned"
    if not _pushed(repo, it.head):
        return MEDIUM, "head is on no remote"
    return LOW, f"merged into {repo.default} by {it.merged_by}, clean, pushed"


def _entry(repo: Repo, it: Item) -> dict:
    risk, reason = classify(repo, it)
    linked = it.worktree is not None and it.worktree != repo.repo
    kind = "stale" if it.state == "stale" else "worktree" if linked else "branch"
    return item(
        kind,
        it.worktree if linked or not it.branch else it.branch,
        risk,
        reason,
        size_bytes=it.size_bytes,
        repo=repo.repo,
        branch=it.branch,
        head=it.head,
        state=it.state,
        merged_by=it.merged_by,
        merged_into=it.merged_into,
        staged=it.staged,
        unstaged=it.unstaged,
        untracked=it.untracked,
        compose_projects=it.compose_projects,
        pr=pr_state(repo, it),
        skip=it.skip,
        steps=[a for a in it.actions if a in TREE_STEPS] if risk == LOW else [],
    )


def git_items(
    repo_roots: list[str], include: list[str], exclude: list[str], options: dict
) -> tuple[list[tuple[Repo, Item, dict]], list[str], bool] | None:
    """
    Args:
        repo_roots: main worktree roots of the repositories to scan, each
            planned with scope `all`.
        include: only items whose branch or worktree path matches one of these.
        exclude: drop items whose branch or worktree path matches one of these.
        options: the plan_repo keyword options but scope.

    Returns:
        (repository, item, plan entry) per chosen item, the warnings and
        whether this runs in the host PID namespace; None for an unknown
        include.
    """
    prepared = prepare(repo_roots, include, exclude, {**options, "scope": "all"})
    if prepared is None:
        return None
    repos, host_ns, chosen = prepared
    warnings = [f"{repo.repo}: {w}" for repo in repos for w in repo.warnings]
    entries = [
        (repo, it, _entry(repo, it))
        for repo in repos
        for it in repo.items
        if chosen(it)
    ]
    return entries, warnings, host_ns


def delete_worktree(repo: Repo, it: Item) -> str:
    """
    Args:
        repo: the planned repository.
        it: the low worktree item as planned; planned again with scope
            `worktree`, so its branch stays, and removed only while low.

    Returns:
        The result execute settles, or skipped when it changed since the plan.

    Raises:
        RuntimeError: when execute settles no result.
    """
    tree_repo = replace(repo, scope="worktree")
    fresh = _rebuild(tree_repo, it)
    risk, reason = classify(tree_repo, fresh)
    if risk != LOW or fresh.head != it.head or fresh.worktree != it.worktree:
        return f"skipped: changed since plan ({reason})"
    execute(tree_repo, fresh)
    if fresh.result is None:
        raise RuntimeError(f"execute settled no result for {it.worktree}")
    return fresh.result
