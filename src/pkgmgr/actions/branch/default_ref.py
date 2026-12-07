from __future__ import annotations

from contextlib import suppress

from pkgmgr.core.git.errors import GitRunError
from pkgmgr.core.git.queries import GitBaseBranchNotFoundError
from pkgmgr.core.git.run import END_OF_OPTIONS

from .held import _git, _symbolic

ALWAYS_PROTECTED = ("main", "master")
DEFAULT_NAMES = ("HEAD", "main", "master")
NO_REMOTE_DEFAULT = (
    "refused: no remote-tracking default (origin, else the only remote: "
    "refs/remotes/<remote>/HEAD, main or master, resolving inside "
    "refs/remotes/<remote>/), so --local cannot tell which branches are merged"
)
NO_TREE_DEFAULT = (
    "no default branch (a remote HEAD, a local or remote-tracking main or "
    "master, or the branch HEAD names, resolving to a commit), so merges "
    "cannot be measured"
)


class NoTreeDefaultError(GitBaseBranchNotFoundError):
    def __init__(self, warnings: list[str]) -> None:
        """
        Args:
            warnings: the warnings the plan gathered before the lookup failed.
        """
        super().__init__(NO_TREE_DEFAULT)
        self.warnings = warnings


def _sha(cwd: str, ref: str) -> str | None:
    try:
        return _git(["rev-parse", "--verify", "--quiet", END_OF_OPTIONS, ref], cwd)
    except GitRunError:
        return None


def _remote_heads(repo_root: str, remotes: list[str]) -> dict[str, str]:
    """
    Args:
        repo_root: main worktree root of the repository.
        remotes: the configured remote names, origin first.

    Returns:
        Remote name -> the ref its `refs/remotes/<remote>/HEAD` names, for
        each remote that has one, in the order of remotes.
    """
    heads: dict[str, str] = {}
    for remote in remotes:
        with suppress(GitRunError):
            heads[remote] = _git(
                ["symbolic-ref", "--short", f"refs/remotes/{remote}/HEAD"], repo_root
            )
    return heads


def _default_remote(remotes: list[str]) -> str | None:
    """
    Pick the one remote whose default scope `local` may measure against.

    Args:
        remotes: the configured remote names.

    Returns:
        origin when configured, else the only remote, else None.
    """
    if "origin" in remotes:
        return "origin"
    return remotes[0] if len(remotes) == 1 else None


def _resolve_within(refs: dict[str, str], ref: str) -> str | None:
    """
    Follow a ref's symref chain without leaving a set of refs.

    Args:
        refs: refs under one prefix, as _symbolic lists them.
        ref: the full ref name to resolve.

    Returns:
        The plain ref the chain ends at, or None when a step leaves refs,
        loops or ref is missing.
    """
    seen: set[str] = set()
    while ref in refs and ref not in seen:
        seen.add(ref)
        if not refs[ref]:
            return ref
        ref = refs[ref]
    return None


def _remote_default(repo_root: str, remotes: list[str]) -> str | None:
    """
    Pick the remote-tracking ref that scope `local` measures merges against.

    Args:
        repo_root: main worktree root of the repository.
        remotes: the configured remote names.

    Returns:
        For the remote _default_remote picks, the plain ref its HEAD, else
        main, else master resolves to while every step stays inside
        `refs/remotes/<remote>/`; else None.
    """
    remote = _default_remote(remotes)
    if remote is None:
        return None
    return _remote_tracking(repo_root, remote, DEFAULT_NAMES)


def _remote_tracking(repo_root: str, remote: str, names: tuple[str, ...]) -> str | None:
    """
    Args:
        repo_root: main worktree root of the repository.
        remote: the remote whose tracking refs are searched.
        names: names under `refs/remotes/<remote>/`, tried in order.

    Returns:
        The plain ref the first existing name resolves to while every step
        stays inside `refs/remotes/<remote>/`; else None.
    """
    refs = _symbolic(repo_root, f"refs/remotes/{remote}")
    for name in names:
        target = _resolve_within(refs, f"refs/remotes/{remote}/{name}")
        if target:
            return target
    return None


def _tree_default(
    repo_root: str, remotes: list[str], heads: dict[str, str], warnings: list[str]
) -> tuple[str, bool]:
    """
    Args:
        repo_root: main worktree root of the repository.
        remotes: the configured remote names, origin first.
        heads: remote name -> the ref its HEAD names, origin first.
        warnings: the warnings gathered so far; a refusal carries them.

    Returns:
        The first of the remote HEAD targets, main, master, each remote's
        remote-tracking main or master (as _remote_tracking resolves them)
        and the branch the main worktree's HEAD names that resolves to a
        commit. HEAD comes last so a checked-out feature branch never
        replaces an existing main or master as the line merges are measured
        against. Second, whether that HEAD branch won: it may not hold a
        branch's original commits, so only ancestors of it count as merged,
        never patch-equivalent ones.

    Raises:
        NoTreeDefaultError: when none of them resolves.
    """
    tracking = [_remote_tracking(repo_root, r, ALWAYS_PROTECTED) for r in remotes]
    trusted = [
        *heads.values(),
        *ALWAYS_PROTECTED,
        *(ref.removeprefix("refs/remotes/") for ref in tracking if ref),
    ]
    candidates = list(trusted)
    with suppress(GitRunError):
        candidates.append(
            _git(["symbolic-ref", "--quiet", "--short", "HEAD"], repo_root)
        )
    for index, ref in enumerate(candidates):
        if _sha(repo_root, f"{ref}^{{commit}}"):
            return ref, index >= len(trusted)
    raise NoTreeDefaultError(warnings)
