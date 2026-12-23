from __future__ import annotations

import os

from pkgmgr.core.git.errors import GitBaseError, GitRunError
from pkgmgr.core.git.queries import fetch_hazards, list_remotes, push_hazards
from pkgmgr.core.git.run import END_OF_OPTIONS, SCAN_FLAGS

from ..default_ref import (
    ALWAYS_PROTECTED,
    NO_REMOTE_DEFAULT,
    NoTreeDefaultError,
    _head_names,
    _remote_default,
    _remote_heads,
    _tree_default,
)
from ..gc_forge import ForgeFacts, fetch_forge_facts
from ..held import _common_dir
from . import probes
from .keeps import _local_upstreams, _opted_out
from .model import (
    NOT_UTF8,
    REMOTE_SCOPES,
    SCOPES,
    SHARED_STORES,
    WALKED_STORES,
    Container,
    PlanOptions,
    PlanTarget,
    Repo,
)
from .probes import _describe, _git
from .scan import _items
from .worktrees import _own_git_dir


def _lines(
    repo_root: str, refs: list[str], remotes: list[str], warnings: list[str]
) -> tuple[dict[str, tuple[str, set[str]]], set[str]]:
    lines: dict[str, tuple[str, set[str]]] = {}
    names: set[str] = set()
    for ref in refs:
        try:
            tip = _git(
                [
                    "rev-parse",
                    "--verify",
                    "--quiet",
                    END_OF_OPTIONS,
                    f"{ref}^{{commit}}",
                ],
                repo_root,
            )
        except GitRunError:
            warnings.append(f"merged-into ref {ref} not found")
            continue
        first_parent = set(
            _git(
                ["rev-list", "--first-parent", END_OF_OPTIONS, ref], repo_root
            ).splitlines()
        )
        lines[ref] = (tip, first_parent)
        owner = next((r for r in remotes if ref.startswith(r + "/")), None)
        names.add(ref[len(owner) + 1 :] if owner else ref)
    return lines, names


def _branch_names(repo_root: str, ref: str, remotes: list[str]) -> set[str]:
    """
    Name the branch a merged-into or default ref is, whatever form it has.

    Args:
        repo_root: main worktree root of the repository.
        ref: the ref as given, e.g. `refs/heads/x`, `x` or `origin/x`.
        remotes: the configured remote names.

    Returns:
        `x` for a ref that resolves to `refs/heads/x` or
        `refs/remotes/<remote>/x`, else nothing.
    """
    out = _git(["rev-parse", "--symbolic-full-name", END_OF_OPTIONS, ref], repo_root)
    full = out.splitlines()[-1] if out else ""
    prefixes = ["refs/heads/", *(f"refs/remotes/{r}/" for r in remotes)]
    return {full.removeprefix(p) for p in prefixes if full.startswith(p)}


def _raise(exc: OSError) -> None:
    raise exc


def _shared_refs(repo_root: str) -> str:
    """
    Detect a ref store that other checkouts share through a symlink.

    Args:
        repo_root: main worktree root of the repository.

    Returns:
        The refusal reason when `refs`, `packed-refs`, `reftable`, `logs` or
        `logs/refs` in the git common dir is a symlink (git-new-workdir), or
        any entry below `refs/`, `reftable/` or `logs/refs/` is, else "".

    Raises:
        OSError: when a directory below them cannot be listed.
    """
    common = _common_dir(repo_root)
    shared = [
        name for name in SHARED_STORES if os.path.islink(os.path.join(common, name))
    ]
    stores = [] if shared else [os.path.join(common, s) for s in WALKED_STORES]
    for store in filter(os.path.isdir, stores):
        for parent, dirs, files in os.walk(store, onerror=_raise):
            shared += [
                os.path.relpath(os.path.join(parent, name), common)
                for name in sorted(dirs + files)
                if os.path.islink(os.path.join(parent, name))
            ]
    if not shared:
        return ""
    return (
        f"refused: {', '.join(shared)} in {common} is a symlink, so checkouts "
        "sharing these refs hold branches git cannot list"
    )


def _echoed(target: PlanTarget) -> dict[str, object]:
    """
    Args:
        target: the repository being planned and its options.

    Returns:
        The Repo fields that echo the plan input unchanged.
    """
    options = target.options
    return {
        "containers": target.containers,
        "host_ns": target.host_ns,
        "sizes": options.sizes,
        "min_age": options.min_age,
        "scope": options.scope,
        "activity": options.activity,
    }


def _refused(target: PlanTarget, reason: str, warnings: list[str]) -> Repo:
    """
    Build a refused repository: no items, nothing deleted.

    Args:
        target: the repository being planned and its options.
        reason: why the repository is refused; also appended to warnings.
        warnings: warnings gathered so far.

    Returns:
        The refused repository.
    """
    return Repo(
        repo=target.root,
        default="",
        remotes=[],
        protected=set(),
        first_parent=set(),
        urls={},
        forge=ForgeFacts(),
        lines={},
        hooks={},
        warnings=[*warnings, reason],
        refused=reason,
        **_echoed(target),
    )


def _fetch(repo_root: str, fetch: bool, warnings: list[str]) -> tuple[list[str], bool]:
    """
    Args:
        repo_root: main worktree root of the repository.
        fetch: fetch every remote first, without auto-maintenance, whose
            worktree-prune deletes the metadata of sandboxed worktrees whose
            gitdir stub is missing.
        warnings: collects the skipped or failed fetch.

    Returns:
        What fetch_hazards finds, any of which skips the fetch, and whether
        the fetch ran and failed.
    """
    hazards = fetch_hazards(repo_root)
    if hazards:
        warnings.append(
            f"fetch and remote branch deletes skipped: the repository config sets "
            f"{', '.join(hazards)}"
        )
    if fetch and not hazards:
        try:
            probes.run(
                [
                    *SCAN_FLAGS,
                    "fetch",
                    "--all",
                    "--prune",
                    "--no-prune-tags",
                    "--quiet",
                    "--no-auto-maintenance",
                    "--no-recurse-submodules",
                ],
                cwd=repo_root,
            )
        except GitRunError as exc:
            warnings.append(f"fetch failed: {_describe(exc)}")
            return hazards, True
    return hazards, False


def _kept_remotes(
    target: PlanTarget, remotes: list[str], hazards: list[str], warnings: list[str]
) -> dict[str, str]:
    """
    Args:
        target: the repository being planned and its options.
        remotes: the configured remote names, origin first.
        hazards: what _fetch found and warned about, which keeps every remote.
        warnings: collects why a single remote is kept.

    Returns:
        Why no branch is deleted on a remote, by remote; empty for a scope
        that deletes none.
    """
    if target.options.scope not in REMOTE_SCOPES:
        return {}
    kept = push_hazards(target.root, remotes)
    if not hazards:
        warnings.extend(f"branches on {name} stay: {why}" for name, why in kept.items())
    return kept


def _default(
    target: PlanTarget,
    remotes: list[str],
    heads: dict[str, str],
    warnings: list[str],
) -> tuple[str | None, str]:
    """
    Args:
        target: the repository being planned and its options.
        remotes: the configured remote names, origin first.
        heads: the remote heads as _remote_heads reads them.
        warnings: collects the tree default's warnings.

    Returns:
        The default ref and, under scope `local`, why the repository is
        refused, else "".
    """
    root = target.root
    if target.options.scope != "local":
        return _tree_default(root, remotes, heads, warnings), ""
    default = _remote_default(root, remotes)
    return default, _shared_refs(root) or (NO_REMOTE_DEFAULT if not default else "")


def _repo(
    target: PlanTarget,
    default: str,
    remotes: list[str],
    heads: dict[str, str],
    warnings: list[str],
) -> Repo:
    """
    Args:
        target: the repository being planned and its options.
        default: its default ref.
        remotes: the configured remote names, origin first.
        heads: the remote heads as _remote_heads reads them.
        warnings: collects the forge, line and hook warnings.

    Returns:
        The repository, without items yet.
    """
    root, options = target.root, target.options
    urls = {r: _git(["remote", "get-url", "--", r], root) for r in remotes}
    forge = (options.forge_source or fetch_forge_facts)(urls)
    if forge.unavailable:
        warnings.append(f"forge unavailable: {forge.unavailable}")
    lines, line_names = _lines(root, options.merged_into, remotes, warnings)
    line_names |= {name for ref in lines for name in _branch_names(root, ref, remotes)}
    bases = _branch_names(root, default, remotes) | line_names
    return Repo(
        repo=root,
        default=default,
        remotes=remotes,
        bases=bases,
        protected={
            *bases,
            *ALWAYS_PROTECTED,
            *_head_names(heads),
            *forge.protected,
        },
        first_parent=set(
            _git(
                ["rev-list", "--first-parent", END_OF_OPTIONS, default], root
            ).splitlines()
        ),
        urls=urls,
        forge=forge,
        lines=lines,
        hooks=_pins(options.hooks, root, warnings),
        warnings=warnings,
        **_echoed(target),
    )


def plan_repo(
    repo_root: str,
    containers: list[Container] | None,
    host_ns: bool,
    options: PlanOptions,
) -> Repo:
    """
    Scan one repository and classify every branch and worktree.

    Args:
        repo_root: main worktree root of the repository.
        containers: compose containers on the host; None when docker is unavailable.
        host_ns: whether this process runs in the host PID namespace.
        options: the plan options, as PlanOptions describes them.

    Returns:
        The repository with its classified items.
    """
    if options.scope not in SCOPES:
        raise ValueError(f"unknown scope {options.scope!r}")
    if options.scope == "local":
        _own_git_dir(repo_root)
    target = PlanTarget(repo_root, containers, host_ns, options)
    warnings: list[str] = []
    hazards, fetch_failed = _fetch(repo_root, options.fetch, warnings)
    if containers is None:
        warnings.append("docker unavailable: worktree items are skipped")
    remotes = sorted(
        list_remotes(cwd=repo_root, scan=True), key=lambda r: (r != "origin", r)
    )
    heads = _remote_heads(repo_root, remotes)
    default, reason = _default(target, remotes, heads, warnings)
    if reason:
        return _refused(target, reason, warnings)
    repo = _repo(target, default, remotes, heads, warnings)
    repo.kept_remotes = _kept_remotes(target, remotes, hazards, warnings)
    repo.fetch_failed = fetch_failed
    repo.items = _items(repo)
    if options.scope == "local":
        repo.opted_out = _opted_out(repo_root)
        repo.upstreams = _local_upstreams(repo_root)
    return repo


def _pins(
    hooks: dict[str, dict[str, list[str]]], repo_root: str, warnings: list[str]
) -> dict[str, list[str]]:
    root = os.path.realpath(repo_root)
    pinned = hooks.get(root, {})
    if not pinned:
        return {}
    owner = os.path.realpath(os.path.dirname(_common_dir(repo_root)))
    if owner != root:
        warnings.append(f"pinned hooks skipped: its git directory belongs to {owner}")
        return {}
    return pinned


def _plan(
    root: str, containers: list[Container] | None, host_ns: bool, options: dict
) -> Repo:
    """
    Plan one repository; refuse, instead of raising, one without a default
    branch, one that git or the filesystem fails on or whose git output is
    not UTF-8.

    Args:
        root: main worktree root of the repository.
        containers: as plan_repo takes them.
        host_ns: as plan_repo takes it.
        options: the PlanOptions fields by name.

    Returns:
        The planned repository with its realpath git common dir, or the
        refused one.
    """
    target = PlanTarget(root, containers, host_ns, PlanOptions(**options))
    try:
        repo = plan_repo(root, containers, host_ns, target.options)
        repo.common = os.path.realpath(_common_dir(root))
        return repo
    except NoTreeDefaultError as exc:
        return _refused(target, str(exc), exc.warnings)
    except UnicodeDecodeError:
        reason = NOT_UTF8
    except (GitBaseError, OSError, ValueError) as exc:
        reason = f"refused: {_describe(exc)}"
    return _refused(target, reason, [])
