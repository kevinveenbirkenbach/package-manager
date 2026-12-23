from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable

from pkgmgr.core.git.errors import GitBaseError, GitRunError
from pkgmgr.core.git.run import END_OF_OPTIONS, strict_env
from pkgmgr.core.prompt import confirmed

from .default_ref import NO_REMOTE_DEFAULT
from .gc_forge import ForgeFacts
from .sweep import probes
from .sweep.execute import _apply, _delete_order, _rebuild, execute
from .sweep.keeps import _keep_by_config
from .sweep.model import (
    CLEANUP_IMAGE,
    COMPOSE_PROJECT,
    FETCH_FAILED,
    FORGE_UNAVAILABLE,
    GITLINK,
    HOST_PRUNE,
    NOT_LINKED,
    NOT_UTF8,
    REFUSAL,
    Container,
    Item,
    PlanOptions,
    Registrations,
    Repo,
)
from .sweep.plan import _branch_names, _plan, plan_repo
from .sweep.probes import (
    _busy,
    _describe,
    _docker,
    _git,
    _inside,
    _process_cwds,
    host_pid_namespace,
)
from .sweep.render import _label, _line, _render, human_size
from .sweep.worktrees import (
    _has_submodules,
    _linked_meta,
    _registrations,
    _worktrees,
    local_repo_root,
    main_repo_root,
)

__all__ = [
    "CLEANUP_IMAGE",
    "COMPOSE_PROJECT",
    "FORGE_UNAVAILABLE",
    "GITLINK",
    "NOT_LINKED",
    "NOT_UTF8",
    "NO_REMOTE_DEFAULT",
    "REFUSAL",
    "Container",
    "Item",
    "PlanOptions",
    "Registrations",
    "Repo",
    "_branch_names",
    "_busy",
    "_describe",
    "_docker",
    "_git",
    "_has_submodules",
    "_inside",
    "_label",
    "_line",
    "_linked_meta",
    "_plan",
    "_process_cwds",
    "_rebuild",
    "_registrations",
    "_worktrees",
    "branch_purge",
    "cleanup",
    "execute",
    "host_pid_namespace",
    "human_size",
    "local_repo_root",
    "main_repo_root",
    "plan_repo",
    "prepare",
]


def _unchecked(repos: list[Repo], chosen: Callable[[Item], bool]) -> bool:
    return any(
        item.unchecked and chosen(item)
        for repo in repos
        for item in repo.items
        if item.worktree is None or repo.scope not in ("branch", "local")
    )


def _exit_code(repos: list[Repo], apply: bool, chosen: Callable[[Item], bool]) -> int:
    """
    Settle the exit code of a cleanup run.

    Args:
        repos: the planned and, with apply, executed repositories.
        apply: whether the plan was executed.
        chosen: whether the run is about an item.

    Returns:
        1 when an applied item failed or a chosen one stayed because something
        could not be read, else 2 when a repository was refused, else 0. A
        branch in a worktree is none that a cleanup of branches could take.
    """
    if apply and (_finish(repos) or _unchecked(repos, chosen)):
        return 1
    return 2 if any(repo.refused for repo in repos) else 0


def _refused_names(root: str) -> set[str] | None:
    """
    Args:
        root: a repository the plan refused.

    Returns:
        Its local and remote branch names and worktree paths, the forms
        `--branch` takes; None when git cannot list them.
    """
    try:
        refs = probes._git(
            ["for-each-ref", "--format=%(refname)", "refs/heads", "refs/remotes"],
            root,
        ).splitlines()
        remotes = probes._git(["remote"], root).split()
        paths = {tree.path for tree in _worktrees(root)}
    except (GitBaseError, OSError, UnicodeError):
        return None
    prefixes = ["refs/heads/", *(f"refs/remotes/{r}/" for r in remotes)]
    names = {ref.removeprefix(p) for ref in refs for p in prefixes if ref.startswith(p)}
    return names | paths


def _unknown_names(repos: list[Repo], include: list[str]) -> list[str]:
    refused = {r.repo: _refused_names(r.repo) for r in repos if r.refused}

    def held(repo: Repo, name: str) -> bool:
        if not repo.refused:
            return repo.may_hold(name)
        names = refused[repo.repo]
        return names is None or bool({name, os.path.abspath(name)} & names)

    return [n for n in include if not any(held(r, n) for r in repos)]


def prepare(
    repo_roots: list[str],
    include: list[str],
    exclude: list[str],
    options: dict,
) -> tuple[list[Repo], bool, Callable[[Item], bool]] | None:
    host_ns = host_pid_namespace()
    local = options["scope"] == "local"
    containers = [] if local else probes.list_compose_containers()
    repos = [_plan(root, containers, host_ns, options) for root in repo_roots]
    unknown = _unknown_names(repos, include)
    if unknown:
        print(f"Unknown --branch: {', '.join(unknown)}", file=sys.stderr)
        return None

    def chosen(item: Item) -> bool:
        return (not include or any(item.matches(n) for n in include)) and not any(
            item.matches(n) for n in exclude
        )

    for repo in repos:
        if repo.scope == "local":
            _keep_by_config(repo, chosen)
    return repos, host_ns, chosen


def _host_prune(repos: list[Repo]) -> None:
    refused = [repo.repo for repo in repos if repo.refused]
    if refused:
        print(
            f"SKIP     docker image and builder prune: refused {', '.join(refused)}",
            file=sys.stderr,
        )
        return
    for args in (["image", "prune", "-f"], ["builder", "prune", "-f"]):
        try:
            probes._docker(args)
        except (subprocess.CalledProcessError, FileNotFoundError) as exc:
            print(f"WARN     {_describe(exc)}", file=sys.stderr)


def _finish(repos: list[Repo]) -> int:
    ran = [item for repo in repos for item in repo.items if item.result]
    if any(i.result.startswith("done") and HOST_PRUNE in i.actions for i in ran):
        _host_prune(repos)
    return 1 if any(item.result.startswith("failed") for item in ran) else 0


def _no_forge_facts(_urls: object) -> ForgeFacts:
    return ForgeFacts()


def cleanup(
    repo_roots: list[str],
    *,
    scope: str,
    apply: bool,
    as_json: bool,
    include: list[str],
    exclude: list[str],
    merged_into: list[str],
    sizes: bool,
    min_age: float | None,
    hooks: dict[str, dict[str, list[str]]],
) -> int:
    """
    Plan, and with apply=True execute, a cleanup of worktrees, branches or both.

    Args:
        repo_roots: main worktree roots of the repositories to scan.
        scope: `worktree` removes clean worktrees whose commits are merged or
            pushed (hook, stack, checkout; the branch stays); `branch` removes
            merged branches without a worktree, local and remote; `all` does
            both in one pass; `local` deletes, with `update-ref -d` against
            the planned sha, each local branch that no worktree, rebase or
            bisect holds, that _keep_by_config does not keep, both re-checked
            right before its delete, which follows the deletes of the
            branches it is the local upstream of, and whose tip is an
            ancestor of the
            remote-tracking
            default or a merged_into line, refuses a repository without such
            a default, and reads no forge token, runs no fetch, push, docker,
            hook or prune.
        apply: execute the plan instead of only printing it.
        as_json: print the plan as JSON instead of text lines.
        include: only items whose branch or worktree path matches one of these.
        exclude: drop items whose branch or worktree path matches one of these.
        merged_into: integration lines (refs) that also count as merged.
        sizes: measure each worktree's disk usage into the plan.
        min_age: skip items younger than this many hours.
        hooks: pinned hooks by managed repository root realpath, from the
            CLI; a worktree-fini hook runs only for a root pinned there.

    Returns:
        As _exit_code settles it; also 2 where this process cannot see the
        programs of the host.
    """
    if scope not in ("worktree", "branch", "all", "local"):
        raise ValueError(f"unknown cleanup scope {scope!r}")
    if apply and not host_pid_namespace():
        print(REFUSAL, file=sys.stderr)
        return 2
    options = {
        "merged_into": merged_into,
        "sizes": sizes,
        "min_age": min_age,
        "scope": scope,
        "activity": False,
        "hooks": hooks,
        "fetch": scope != "local",
        "forge_source": _no_forge_facts if scope == "local" else None,
    }
    if scope != "local":
        return _run(repo_roots, options, include, exclude, apply, as_json)
    with strict_env():
        bad = _bad_lines(repo_roots, merged_into)
        if bad:
            print(f"Refusing: {bad}", file=sys.stderr)
            return 2
        return _run(repo_roots, options, include, exclude, apply, as_json)


def _bad_lines(repo_roots: list[str], merged_into: list[str]) -> str:
    """
    Check that every merged-into ref of scope `local` names one branch.

    Args:
        repo_roots: main worktree roots of the repositories to scan; one git
            cannot read is left to the planning, which refuses it.
        merged_into: the refs as given.

    Returns:
        Why a ref is refused, when in some repository it is unknown or
        `rev-parse --symbolic-full-name` does not name exactly one ref under
        `refs/heads/` or `refs/remotes/`, else "".
    """
    for root in repo_roots:
        for ref in merged_into:
            try:
                out = _git(
                    ["rev-parse", "--symbolic-full-name", END_OF_OPTIONS, ref], root
                )
            except GitRunError:
                return f"--merged-into {ref} names no ref in {root}"
            except (GitBaseError, OSError, ValueError):
                break
            names = [line for line in out.splitlines() if line != END_OF_OPTIONS]
            if len(names) != 1 or not names[0].startswith(
                ("refs/heads/", "refs/remotes/")
            ):
                return (
                    f"--merged-into {ref} is not exactly one branch or "
                    f"remote-tracking ref in {root}"
                )
    return ""


def _run(
    repo_roots: list[str],
    options: dict,
    include: list[str],
    exclude: list[str],
    apply: bool,
    as_json: bool,
) -> int:
    """
    Plan, print and with apply execute a cleanup, as cleanup describes it.

    Args:
        repo_roots: main worktree roots of the repositories to scan.
        options: the PlanOptions fields by name.
        include: as cleanup takes it.
        exclude: as cleanup takes it.
        apply: as cleanup takes it.
        as_json: as cleanup takes it.

    Returns:
        2 for an unknown include, else as _exit_code settles it.
    """
    prepared = prepare(repo_roots, include, exclude, options)
    if prepared is None:
        return 2
    repos, host_ns, chosen = prepared

    if apply:
        for repo in repos:
            todo = [item for item in repo.items if item.eligible and chosen(item)]
            for item in _delete_order(repo, todo) if repo.scope == "local" else todo:
                _apply(repo, item)
                print(
                    f"[{options['scope']}] {item.branch or item.worktree}: "
                    f"{item.result}",
                    file=sys.stderr,
                )
    _render(repos, host_ns, chosen, as_json)
    return _exit_code(repos, apply, chosen)


def branch_purge(
    repo_roots: list[str],
    *,
    include: list[str],
    exclude: list[str],
    merged_into: list[str],
    sizes: bool,
    min_age: float | None,
    hooks: dict[str, dict[str, list[str]]],
) -> int:
    """
    Delete unmerged or dirty items after a y/N confirmation per item, and say
    of each other one why it stays.

    Args:
        repo_roots: main worktree roots of the repositories to scan.
        include: only items whose branch or worktree path matches one of these.
        exclude: drop items whose branch or worktree path matches one of these.
        merged_into: integration lines (refs) that also count as merged.
        sizes: measure each worktree's disk usage into the prompt line.
        min_age: skip items younger than this many hours.
        hooks: pinned hooks by managed repository root realpath, from the
            CLI; a worktree-fini hook runs only for a root pinned there.

    Returns:
        As _exit_code settles it; also 2 where this process cannot see the
        programs of the host.
    """
    if not host_pid_namespace():
        print(REFUSAL, file=sys.stderr)
        return 2
    options = {
        "merged_into": merged_into,
        "sizes": sizes,
        "min_age": min_age,
        "scope": "purge",
        "activity": False,
        "hooks": hooks,
    }
    prepared = prepare(repo_roots, include, exclude, options)
    if prepared is None:
        return 2
    repos, _, chosen = prepared

    def meant(item: Item) -> bool:
        return item.state in ("unmerged", "dirty") and chosen(item)

    for repo in repos:
        _report_purge_repo(repo)
        for item in filter(meant, repo.items):
            if item.eligible:
                _purge(repo, item)
            elif item.skip and not repo.fetch_failed:
                print(_line(item))
    return _exit_code(repos, True, meant)


def _report_purge_repo(repo: Repo) -> None:
    """
    Args:
        repo: a planned repository; a refusal prints its warnings, a failed
            fetch says that every delete waits for the next run.
    """
    if repo.refused:
        for warning in repo.warnings[:-1]:
            print(f"{repo.repo}: {warning}", file=sys.stderr)
        print(f"Refusing {repo.repo}: {repo.refused}", file=sys.stderr)
    elif repo.fetch_failed:
        print(
            f"Deferring every delete in {repo.repo}: {FETCH_FAILED}; "
            "run purge again once the fetch works",
            file=sys.stderr,
        )


def _purge(repo: Repo, item: Item) -> None:
    print(_line(item))
    print(f"  removes: {', '.join(item.actions)}")
    if confirmed("Delete this item? This is destructive!"):
        execute(repo, item)
        print(f"  -> {item.result}")
