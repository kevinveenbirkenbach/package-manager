from __future__ import annotations

import os
from collections.abc import Callable

from pkgmgr.core.git.errors import GitBaseError, GitRunError
from pkgmgr.core.git.queries import UNSAFE_CONFIG, list_remotes, local_config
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
from .classify import _items
from .keeps import _local_upstreams, _opted_out
from .model import (
    NOT_UTF8,
    SCOPES,
    SHARED_STORES,
    WALKED_STORES,
    Container,
    Repo,
)
from .probes import _describe, _git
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


def _refused(
    repo_root: str,
    containers: list[Container] | None,
    host_ns: bool,
    reason: str,
    warnings: list[str],
    *,
    scope: str,
    sizes: bool,
    min_age: float | None,
    activity: bool,
    **_options: object,
) -> Repo:
    """
    Build a refused repository: no items, nothing deleted.

    Args:
        repo_root: main worktree root of the repository.
        containers: as plan_repo takes them.
        host_ns: as plan_repo takes it.
        reason: why the repository is refused; also appended to warnings.
        warnings: warnings gathered so far.
        scope: the planned scope.
        sizes: as plan_repo takes it.
        min_age: as plan_repo takes it.
        activity: as plan_repo takes it.
        _options: the other plan_repo options, unused.

    Returns:
        The refused repository.
    """
    return Repo(
        repo=repo_root,
        default="",
        remotes=[],
        protected=set(),
        first_parent=set(),
        urls={},
        forge=ForgeFacts(),
        containers=containers,
        host_ns=host_ns,
        lines={},
        sizes=sizes,
        min_age=min_age,
        scope=scope,
        activity=activity,
        hooks={},
        warnings=[*warnings, reason],
        refused=reason,
    )


def plan_repo(
    repo_root: str,
    containers: list[Container] | None,
    host_ns: bool,
    *,
    merged_into: list[str],
    sizes: bool,
    min_age: float | None,
    scope: str,
    activity: bool,
    hooks: dict[str, dict[str, list[str]]],
    fetch: bool = True,
    forge_source: Callable[[dict[str, str]], ForgeFacts] | None = None,
) -> Repo:
    """
    Scan one repository and classify every branch and worktree.

    Args:
        repo_root: main worktree root of the repository.
        containers: compose containers on the host; None when docker is unavailable.
        host_ns: whether this process runs in the host PID namespace.
        merged_into: integration lines (refs) that also count as merged; each is protected.
        sizes: measure each worktree's disk usage into size_bytes.
        min_age: skip items whose newest commit, worktree index or changed file is younger (hours).
        scope: one of SCOPES; decides which actions an item gets.
        activity: record last_activity on every item, not only under min_age.
        hooks: realpath of a managed repository's root -> hook name -> argv,
            as the CLI binds `worktree_hooks`; only repo_root's entry is used,
            and only while repo_root's git directory is its own.
        fetch: fetch every remote first; the tree scan reads the known refs only.
        forge_source: remote name -> URL to forge facts; fetch_forge_facts by default.

    Returns:
        The repository with its classified items.
    """
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope!r}")
    if scope == "local":
        _own_git_dir(repo_root)
    warnings: list[str] = []
    unsafe = local_config(repo_root, UNSAFE_CONFIG)
    if unsafe:
        warnings.append(
            f"fetch and remote branch deletes skipped: the repository config sets "
            f"{', '.join(unsafe)}"
        )
    if fetch and not unsafe:
        try:
            # Auto-maintenance runs worktree-prune, which deletes the metadata of
            # sandboxed worktrees whose gitdir stub is missing.
            probes.run(
                [
                    *SCAN_FLAGS,
                    "fetch",
                    "--all",
                    "--prune",
                    "--quiet",
                    "--no-auto-maintenance",
                    "--no-recurse-submodules",
                ],
                cwd=repo_root,
            )
        except GitRunError as exc:
            warnings.append(f"fetch failed: {_describe(exc)}")
    if containers is None:
        warnings.append("docker unavailable: worktree items are skipped")

    remotes = sorted(
        list_remotes(cwd=repo_root, scan=True), key=lambda r: (r != "origin", r)
    )
    heads = _remote_heads(repo_root, remotes)
    if scope == "local":
        default = _remote_default(repo_root, remotes)
        reason = _shared_refs(repo_root) or (NO_REMOTE_DEFAULT if not default else "")
        if reason:
            return _refused(
                repo_root,
                containers,
                host_ns,
                reason,
                warnings,
                scope=scope,
                sizes=sizes,
                min_age=min_age,
                activity=activity,
            )
    else:
        default = _tree_default(repo_root, remotes, heads, warnings)

    urls = {r: _git(["remote", "get-url", "--", r], repo_root) for r in remotes}
    forge = (forge_source or fetch_forge_facts)(urls)
    if forge.unavailable:
        warnings.append(f"forge unavailable: {forge.unavailable}")
    lines, line_names = _lines(repo_root, merged_into, remotes, warnings)
    if scope == "local":
        line_names |= {
            name for ref in lines for name in _branch_names(repo_root, ref, remotes)
        }

    repo = Repo(
        repo=repo_root,
        default=default,
        remotes=remotes,
        protected={
            *_branch_names(repo_root, default, remotes),
            *ALWAYS_PROTECTED,
            *_head_names(heads),
            *forge.protected,
            *line_names,
        },
        first_parent=set(
            _git(
                ["rev-list", "--first-parent", END_OF_OPTIONS, default], repo_root
            ).splitlines()
        ),
        urls=urls,
        forge=forge,
        containers=containers,
        host_ns=host_ns,
        lines=lines,
        sizes=sizes,
        min_age=min_age,
        scope=scope,
        activity=activity,
        hooks=_pins(hooks, repo_root, warnings),
        warnings=warnings,
        unsafe=unsafe,
    )
    repo.items = _items(repo)
    if scope == "local":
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
    branch, and under scope `local` also one that git or the filesystem fails
    on or whose git output is not UTF-8.

    Args:
        root: main worktree root of the repository.
        containers: as plan_repo takes them.
        host_ns: as plan_repo takes it.
        options: the plan_repo keyword options.

    Returns:
        The planned repository, under scope `local` with its realpath git
        common dir, or the refused one.
    """
    if options["scope"] != "local":
        try:
            return plan_repo(root, containers, host_ns, **options)
        except NoTreeDefaultError as e:
            return _refused(root, containers, host_ns, str(e), e.warnings, **options)
    try:
        repo = plan_repo(root, containers, host_ns, **options)
        repo.common = os.path.realpath(_common_dir(root))
        return repo
    except UnicodeDecodeError:
        reason = NOT_UTF8
    except (GitBaseError, OSError, ValueError) as exc:
        reason = f"refused: {_describe(exc)}"
    return _refused(root, containers, host_ns, reason, [], **options)
