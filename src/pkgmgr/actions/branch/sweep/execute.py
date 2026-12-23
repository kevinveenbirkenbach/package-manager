from __future__ import annotations

import os
import subprocess
from graphlib import CycleError, TopologicalSorter

from pkgmgr.actions.gc.graphs import drop_graphs
from pkgmgr.actions.worktree.hooks import FINI_HOOK, hook_command, run_hook
from pkgmgr.core.git.errors import GitBaseError, GitRunError
from pkgmgr.core.git.queries import push_hazards
from pkgmgr.core.git.run import SCAN_FLAGS

from ..default_ref import _sha
from ..held import _common_dir, _held_branches, foreign_hold, holds_or_error
from ..nofollow import remove_tree
from . import probes
from .classify import _snapshot
from .holds.skips import new_loss
from .keeps import _config_keeps, _local_upstreams, _opted_out
from .model import CLEANUP_IMAGE, NOT_LINKED, REMOTE_BRANCH, VOLUMES, Item, Repo
from .probes import _busy, _describe, _git
from .scan import _build
from .worktrees import _linked_meta, _read_worktree, _registrations


def _remote_refusal(repo: Repo, item: Item) -> str | None:
    remotes = [
        action.removeprefix(REMOTE_BRANCH)
        for action in item.actions
        if action.startswith(REMOTE_BRANCH)
    ]
    return next(iter(push_hazards(repo.repo, remotes).values()), None)


def _foreign_owned(path: str) -> bool:
    uid = os.getuid()
    if os.lstat(path).st_uid != uid:
        return True
    for root, dirs, files in os.walk(path):
        for name in (*dirs, *files):
            if os.lstat(os.path.join(root, name)).st_uid != uid:
                return True
    return False


def _remove_worktree(repo_root: str, path: str) -> list[str]:
    meta = _linked_meta(_registrations(repo_root), path)
    if meta is None:
        raise RuntimeError(f"{path}: {NOT_LINKED}")

    if _foreign_owned(path):
        parent, name = os.path.split(path.rstrip("/"))
        probes._docker(
            [
                "run",
                "--rm",
                "-v",
                f"{parent}:/w",
                CLEANUP_IMAGE,
                "rm",
                "-rf",
                f"/w/{name}",
            ]
        )
    else:
        remove_tree(path)
    if os.path.lexists(path):
        raise RuntimeError(f"worktree {path} still exists; metadata {meta} kept")
    remove_tree(meta)
    return drop_graphs(path)


def _rebuild(repo: Repo, item: Item) -> Item:
    if "worktree" in item.actions:
        repo.containers = probes.list_compose_containers()
    trees, snapshot = _snapshot(repo)
    tree = next(
        (
            t
            for t in trees
            if (t.branch == item.branch if item.branch else t.path == item.worktree)
        ),
        None,
    )
    return _build(repo, item.branch, tree, snapshot)


def _fingerprint(item: Item) -> tuple:
    return (
        item.state,
        item.reason,
        item.skip,
        item.local_sha,
        item.head,
        item.changes,
        item.remotes,
        item.worktree,
        item.compose_projects,
        item.actions,
    )


def _run_fini_hook(repo: Repo, path: str) -> None:
    run_hook(
        FINI_HOOK,
        hook_command(FINI_HOOK, repo.hooks[FINI_HOOK], path, None),
        path,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _hook_hold(repo: Repo, item: Item) -> str | None:
    """
    Args:
        repo: the planned repository.
        item: an item whose actions delete its local branch.

    Returns:
        What holds the branch beyond the item's own linked worktree, as
        foreign_hold reads it, or why the holds are unreadable; else None.
    """
    holds = holds_or_error(repo.repo)
    if isinstance(holds, Exception):
        return f"holds unreadable: {_describe(holds)}"
    meta = _linked_meta(_registrations(repo.repo), item.worktree)
    return foreign_hold(holds.get(item.branch) or [], meta)


def _changed_by_hook(repo: Repo, item: Item) -> str | None:
    path = item.worktree
    dirty, unread, _ = _read_worktree(Item(branch=None, worktree=path), True)
    if unread or dirty:
        return unread or f"dirty: {dirty} paths"
    if _sha(path, "HEAD") != item.head:
        return "HEAD moved"
    if item.branch and _sha(repo.repo, f"refs/heads/{item.branch}") != item.local_sha:
        return f"branch {item.branch} moved"
    hold = _hook_hold(repo, item) if "local-branch" in item.actions else None
    if hold:
        return hold
    return _busy(probes._process_cwds(), path) if repo.host_ns else None


def _drop_branch_config(repo_root: str, branch: str) -> str | None:
    """
    Remove a deleted branch's `branch.<name>` section, as `branch -D` does,
    from the config file in the repository's own git common dir.

    Args:
        repo_root: main worktree root of the repository.
        branch: the deleted branch; a missing section is no error.

    Returns:
        None, or a note why the section was kept, e.g. a locked config.
    """
    config = os.path.join(_common_dir(repo_root), "config")
    try:
        _git(
            ["config", "--file", config, "--remove-section", f"branch.{branch}"],
            repo_root,
        )
    except GitRunError as exc:
        stderr = (exc.stderr or "").strip()
        if "no such section" in stderr.lower():
            return None
        return f"config branch.{branch} kept: {(stderr or str(exc)).splitlines()[0]}"
    return None


def _delete_branch(repo_root: str, item: Item) -> str | None:
    """
    Args:
        repo_root: main worktree root of the repository.
        item: the planned item; its branch is deleted at its local_sha only.

    Returns:
        None, or a note why the branch's config section was kept.

    Raises:
        RuntimeError: when a worktree checks the branch out, rebases or
            bisects it, or a symbolic ref points at it.
        GitBaseError: when the branch moved since the plan.
    """
    held = _held_branches(repo_root).get(item.branch)
    if held:
        raise RuntimeError(f"branch {item.branch} is held: {held}")
    _git(
        ["update-ref", "--no-deref", "-d", f"refs/heads/{item.branch}", item.local_sha],
        repo_root,
    )
    return _drop_branch_config(repo_root, item.branch)


def _preflight(repo: Repo, item: Item) -> str | None:
    """
    Args:
        repo: the planned repository.
        item: an eligible item of it.

    Returns:
        The item's failed or skipped result when it must not run, else None.
    """
    try:
        fresh = _rebuild(repo, item)
    except (RuntimeError, OSError, ValueError) as exc:
        return f"failed: {_describe(exc)}"
    if _fingerprint(fresh) != _fingerprint(item):
        return f"skipped: changed since plan ({fresh.skip or fresh.reason})"
    refusal = _remote_refusal(repo, item)
    if refusal:
        return f"skipped: {refusal}"
    removes_tree = "worktree" in item.actions
    if removes_tree and _linked_meta(_registrations(repo.repo), item.worktree) is None:
        return f"skipped: {NOT_LINKED}"
    return None


def _teardown(repo: Repo, item: Item, notes: list[str]) -> str | None:
    """
    Args:
        repo: the planned repository.
        item: an item whose actions remove its worktree.
        notes: collects the images kept.

    Returns:
        The skipped result when the fini hook changed the worktree, else None.

    Raises:
        subprocess.CalledProcessError: when the hook or docker compose fails.
        RuntimeError: when the worktree cannot be removed.
        OSError: when the worktree cannot be read or removed.
    """
    if f"hook:{FINI_HOOK}" in item.actions:
        _run_fini_hook(repo, item.worktree)
        changed = _changed_by_hook(repo, item) or new_loss(repo, item)
        if changed:
            return f"skipped: changed during {FINI_HOOK} ({changed})"
    for project in item.compose_projects:
        volumes = ["-v"] if f"{VOLUMES}{project}" in item.actions else []
        probes._docker(["compose", "-p", project, "down", *volumes, "--remove-orphans"])
    for image in item.images:
        try:
            probes._docker(["image", "rm", image])
        except subprocess.CalledProcessError:
            notes.append(f"image kept: {image}")
    notes += _remove_worktree(repo.repo, item.worktree)
    return None


def _delete_remotes(repo: Repo, item: Item) -> None:
    for remote, sha in item.remotes.items():
        if f"{REMOTE_BRANCH}{remote}" not in item.actions:
            continue
        probes.run(
            [
                *SCAN_FLAGS,
                "push",
                f"--force-with-lease=refs/heads/{item.branch}:{sha}",
                "--",
                remote,
                f":refs/heads/{item.branch}",
            ],
            cwd=repo.repo,
        )


def _execute(repo: Repo, item: Item) -> str:
    """
    Args:
        repo: the planned repository.
        item: an eligible item of it.

    Returns:
        The item's blocked or skipped result, else done with its notes.

    Raises:
        subprocess.CalledProcessError: when the hook, docker or git fails.
        RuntimeError: when the worktree or branch cannot be removed.
        OSError: when the worktree cannot be read or removed.
        ValueError: when git output cannot be read.
    """
    notes: list[str] = []
    blocked = _preflight(repo, item)
    if blocked:
        return blocked
    skipped = _teardown(repo, item, notes) if "worktree" in item.actions else None
    if skipped:
        return skipped
    if "local-branch" in item.actions:
        notes.extend(filter(None, [_delete_branch(repo.repo, item)]))
    _delete_remotes(repo, item)
    return "; ".join(["done", *notes])


def execute(repo: Repo, item: Item) -> None:
    try:
        item.result = _execute(repo, item)
    except (subprocess.CalledProcessError, RuntimeError, OSError, ValueError) as exc:
        item.result = f"failed: {_describe(exc)}"


def _gone(repo: Repo) -> str:
    """
    Check that a repository planned with scope `local` is still the one
    planned and that its targets still resolve.

    Args:
        repo: the planned repository.

    Returns:
        Why its remaining items must be skipped, else "".
    """
    try:
        if os.path.realpath(_common_dir(repo.repo)) != repo.common:
            return f"repository {repo.repo} is no longer the planned one"
        gone = [
            ref
            for ref in (repo.default, *repo.lines)
            if _sha(repo.repo, f"{ref}^{{commit}}") is None
        ]
    except (GitBaseError, OSError, ValueError) as exc:
        return f"repository {repo.repo} unreadable: {_describe(exc)}"
    return f"target {', '.join(gone)} is gone" if gone else ""


def _delete_order(repo: Repo, items: list[Item]) -> list[Item]:
    """
    Args:
        repo: a repository planned with scope `local`.
        items: its eligible chosen items, in plan order.

    Returns:
        The items with each branch before its local upstream, as the plan
        read them; plan order on an upstream cycle, whose members the
        re-check of _delete_local then keeps.
    """
    by_name = {item.branch: item for item in items}
    graph: dict[str, set[str]] = {name: set() for name in by_name}
    for child, parent in sorted(repo.upstreams):
        if child != parent and child in by_name and parent in by_name:
            graph[parent].add(child)
    try:
        return [by_name[name] for name in TopologicalSorter(graph).static_order()]
    except CycleError:
        return items


def _delete_local(repo: Repo, item: Item) -> None:
    """
    Args:
        repo: a repository planned with scope `local`.
        item: an eligible item, deleted after every planned branch whose
            local upstream it is; it ends done, or skipped when its holds,
            then its `deleteMerged` and the upstreams of every branch still
            present, re-read right before the delete, keep it.

    Raises:
        GitBaseError: when git cannot re-read the repository or the sha moved.
        OSError: when a state file cannot be read.
        ValueError: when a state file is not UTF-8.
    """
    fresh = _rebuild(repo, item)
    if _fingerprint(fresh) != _fingerprint(item):
        item.result = f"skipped: changed since plan ({fresh.skip or fresh.reason})"
        return
    kept = _config_keeps(
        _opted_out(repo.repo), _local_upstreams(repo.repo), {item.branch}
    ).get(item.branch)
    if kept:
        item.result = f"skipped: changed since plan ({kept})"
        return
    note = _delete_branch(repo.repo, item)
    item.result = "; ".join(["done", *([note] if note else [])])


def _apply(repo: Repo, item: Item) -> None:
    """
    Execute one planned item; under scope `local` without raising.

    Args:
        repo: the planned repository.
        item: an eligible item; under scope `local` it ends with a done,
            failed or skipped result, skipped as _gone tells.
    """
    if repo.scope != "local":
        execute(repo, item)
        return
    gone = _gone(repo)
    if gone:
        item.result = f"skipped: {gone}"
        return
    try:
        _delete_local(repo, item)
    except (RuntimeError, OSError, ValueError) as exc:
        item.result = f"failed: {_describe(exc)}"
