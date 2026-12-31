from __future__ import annotations

from pkgmgr.core.git.errors import GitBaseError, GitRunError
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


def names_one_branch(repo_root: str, ref: str) -> bool:
    """
    Args:
        repo_root: main worktree root of the repository.
        ref: a ref as the user gave it.

    Returns:
        Whether `rev-parse --symbolic-full-name` resolves it to exactly one ref
        under `refs/heads/` or `refs/remotes/`, so neither to a tag of the same
        name nor to a bare commit.

    Raises:
        GitRunError: when it names nothing.
    """
    out = _git(["rev-parse", "--symbolic-full-name", END_OF_OPTIONS, ref], repo_root)
    names = [line for line in out.splitlines() if line != END_OF_OPTIONS]
    return len(names) == 1 and names[0].startswith(("refs/heads/", "refs/remotes/"))


def _remote_heads(repo_root: str, remotes: list[str]) -> dict[str, str]:
    """
    Args:
        repo_root: main worktree root of the repository.
        remotes: the configured remote names, origin first.

    Returns:
        Remote name -> the full ref its symbolic `refs/remotes/<remote>/HEAD`
        resolves to inside `refs/remotes/<remote>/`, for each remote that has
        one, in the order of remotes.
    """
    heads = {r: _remote_tracking(repo_root, r, ("HEAD",)) for r in remotes}
    return {remote: ref for remote, ref in heads.items() if ref}


def _head_names(heads: dict[str, str]) -> set[str]:
    """
    Args:
        heads: remote name -> its validated HEAD target, as _remote_heads
            returns it.

    Returns:
        The branch name each remote's HEAD names on that remote.
    """
    return {ref.removeprefix(f"refs/remotes/{r}/") for r, ref in heads.items()}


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
    return None if remote is None else remote_default_ref(repo_root, remote)


def remote_default_ref(repo_root: str, remote: str) -> str | None:
    """
    Args:
        repo_root: main worktree root of the repository.
        remote: the remote name.

    Returns:
        The plain ref the remote's HEAD, else main, else master resolves to
        while every step stays inside `refs/remotes/<remote>/`; else None.
    """
    return _remote_tracking(repo_root, remote, DEFAULT_NAMES)


def _remote_tracking(repo_root: str, remote: str, names: tuple[str, ...]) -> str | None:
    """
    Args:
        repo_root: main worktree root of the repository.
        remote: the remote whose tracking refs are searched.
        names: names under `refs/remotes/<remote>/`, tried in order.

    Returns:
        The plain ref the first existing name resolves to while every step
        stays inside `refs/remotes/<remote>/`, HEAD only when it is a
        symbolic ref; else None.
    """
    refs = _symbolic(repo_root, f"refs/remotes/{remote}")
    for name in names:
        ref = f"refs/remotes/{remote}/{name}"
        if name == "HEAD" and not refs.get(ref):
            continue
        target = _resolve_within(refs, ref)
        if target:
            return target
    return None


def _tree_candidates(
    repo_root: str, remotes: list[str], heads: dict[str, str]
) -> list[str]:
    """
    Args:
        repo_root: main worktree root of the repository.
        remotes: as _tree_default takes them.
        heads: as _tree_default takes them.

    Returns:
        The refs that may be the default, in the order of _tree_default.
    """
    tracking = [
        _remote_tracking(repo_root, r, (name,))
        for r in remotes
        for name in ALWAYS_PROTECTED
    ]
    lacks_head = heads and "origin" in remotes and "origin" not in heads
    first = tracking[: len(ALWAYS_PROTECTED)] if lacks_head else []
    local = [f"refs/heads/{name}" for name in ALWAYS_PROTECTED]
    return [*filter(None, [*first, *heads.values(), *local, *tracking])]


def _tree_default(
    repo_root: str, remotes: list[str], heads: dict[str, str], warnings: list[str]
) -> str:
    """
    Args:
        repo_root: main worktree root of the repository.
        remotes: the configured remote names, origin first.
        heads: remote name -> its validated HEAD target, as _remote_heads
            returns it.
        warnings: the warnings gathered so far; a refusal carries them.

    Returns:
        The first that resolves to a commit of: origin's remote-tracking main
        or master when only other remotes have a HEAD, each remote's HEAD
        target, local main, local master, each remote's remote-tracking main
        or master, by git's shortest unambiguous name for it, else by its full
        ref name when every short name is ambiguous. Remote refs count only
        as _remote_tracking resolves them, inside `refs/remotes/<remote>/`.
        A checked-out branch never becomes the default: it may hold commits
        of unmerged branches stacked below it.

    Raises:
        NoTreeDefaultError: when none of them resolves.
    """
    for ref in _tree_candidates(repo_root, remotes, heads):
        if _sha(repo_root, f"{ref}^{{commit}}"):
            return _git(["rev-parse", "--abbrev-ref=strict", ref], repo_root) or ref
    raise NoTreeDefaultError(warnings)


def upstream_default(root: str, remotes: list[str]) -> str | None:
    """
    Args:
        root: main worktree root of the repository.
        remotes: the configured remote names.

    Returns:
        The default branch of the remote upstream, None without that remote or when
        git cannot tell.
    """
    if "upstream" not in remotes:
        return None
    try:
        return remote_default_ref(root, "upstream")
    except (GitBaseError, OSError):
        return None
