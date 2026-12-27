from __future__ import annotations

import os

from pkgmgr.core.git.errors import GitBaseError, GitRunError
from pkgmgr.core.git.queries import FILTER_CONFIG, local_config
from pkgmgr.core.git.run import strict_env

from ..held import _common_dir
from ..nofollow import canonical
from .changes import worktree_status
from .model import (
    GITLINK,
    NOT_UTF8,
    STATUS_FAILED,
    TRACK,
    Item,
    Registrations,
    Tracking,
    Worktree,
)
from .probes import _describe, _git

SUBMODULES = "status skipped: submodules, whose config the scan cannot vet"


def main_repo_root(cwd: str) -> str:
    """
    Resolve the main worktree of the repository cwd belongs to.

    Args:
        cwd: a directory inside a checkout, also of a submodule or a
            repository with a separate git dir.

    Returns:
        The directory around cwd's git common dir when it holds that
        repository, else what local_repo_root finds: a submodule's git dir
        lies in the repository above it.

    Raises:
        GitBaseError: when cwd is in no repository, or as local_repo_root.
    """
    common = _common_dir(cwd)
    root = os.path.dirname(common)
    try:
        owned = os.path.realpath(_common_dir(root)) == os.path.realpath(common)
    except GitBaseError:
        owned = False
    return root if owned else local_repo_root(cwd)


def local_repo_root(cwd: str) -> str:
    """
    Resolve the main worktree of the repository cwd belongs to, for scope
    `local`.

    Args:
        cwd: a directory inside a checkout, also of a submodule or a
            repository with a separate git dir.

    Returns:
        `git rev-parse --show-toplevel` when cwd is in the main worktree,
        else the first `git worktree list` entry; either way of cwd's own
        repository.

    Raises:
        GitBaseError: when that root's git common dir is not cwd's, when
            cwd's git dir is not its repository's own (see _own_git_dir),
            when either is no repository, or when git output is not UTF-8.
    """
    try:
        with strict_env():
            common, git_dir = _own_git_dir(cwd)
            in_main = git_dir == common
            root = (in_main and _toplevel(cwd)) or _worktrees(cwd)[0].path
            root_common = os.path.realpath(_common_dir(root))
    except UnicodeDecodeError as exc:
        raise GitBaseError(f"{NOT_UTF8} for {cwd!r}") from exc
    except OSError as exc:
        raise GitBaseError(f"{cwd}: {exc}") from exc
    if root_common != common:
        raise GitBaseError(
            f"{cwd}: main worktree {root} belongs to another repository than {common}"
        )
    return root


def _own_git_dir(cwd: str) -> tuple[str, str]:
    """
    Resolve cwd's git common dir and git dir, refusing a foreign git dir.

    Args:
        cwd: a directory inside a checkout or a git dir.

    Returns:
        The realpaths of `git rev-parse --git-common-dir` and
        `--absolute-git-dir`.

    Raises:
        GitBaseError: when the git dir is neither the common dir nor directly
            under `<common>/worktrees/`.
    """
    common = os.path.realpath(_common_dir(cwd))
    git_dir = os.path.realpath(_git(["rev-parse", "--absolute-git-dir"], cwd))
    if git_dir != common and os.path.dirname(git_dir) != os.path.join(
        common, "worktrees"
    ):
        raise GitBaseError(
            f"{cwd}: git dir {git_dir} is neither {common} nor directly under "
            f"{common}/worktrees"
        )
    return common, git_dir


def _toplevel(cwd: str) -> str:
    """
    Read the work tree root of cwd's checkout.

    Args:
        cwd: a directory inside a checkout.

    Returns:
        `git rev-parse --show-toplevel`, or "" in a bare repository.
    """
    try:
        return _git(["rev-parse", "--show-toplevel"], cwd)
    except GitRunError:
        return ""


def _registrations(repo_root: str) -> Registrations:
    base = os.path.join(_common_dir(repo_root), "worktrees")
    claims: dict[str, list[str]] = {}
    for entry in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        entry_dir = os.path.join(base, entry)
        target = _pointer(os.path.join(entry_dir, "gitdir"), entry_dir)
        if target:
            claims.setdefault(target, []).append(entry)
    return base, claims


def _stale(repo_root: str) -> list[Item]:
    base = os.path.join(_common_dir(repo_root), "worktrees")
    items: list[Item] = []
    for entry in sorted(os.listdir(base)) if os.path.isdir(base) else []:
        meta = os.path.join(base, entry)
        gitdir = os.path.join(meta, "gitdir")
        if not os.path.isfile(gitdir) or os.path.getsize(gitdir) == 0:
            reason = "metadata without gitdir, not pruned"
        else:
            with open(gitdir, encoding="utf-8") as fh:
                target = fh.read().strip()
            if os.path.exists(target):
                continue
            reason = f"checkout {os.path.dirname(target)} missing, not pruned"
        items.append(Item(branch=None, worktree=meta, state="stale", reason=reason))
    return items


def _linked_meta(registrations: Registrations, path: str) -> str | None:
    """
    Resolve a worktree's metadata directory through its `.git` file.

    Args:
        registrations: `<common>/worktrees` and, per gitdir target, the
            registrations naming it, from _registrations.
        path: worktree path as `git worktree list` derives it from the
            writable `<common>/worktrees/<id>/gitdir`, so possibly forged.

    Returns:
        `<common>/worktrees/<id>` when path, the registration and
        `<common>/worktrees` are canonical, path's `.git` resolves to that
        registration and it is the only registration whose gitdir names
        `<path>/.git`, else None.
    """
    base, claims = registrations
    if not (canonical(path) and canonical(base)):
        return None
    git_file = os.path.join(path, ".git")
    meta = _pointer(git_file, path)
    if meta is None or os.path.dirname(meta) != base or not canonical(meta):
        return None
    return meta if claims.get(git_file) == [os.path.basename(meta)] else None


def _pointer(file: str, relative_to: str) -> str | None:
    if not os.path.isfile(file):
        return None
    try:
        with open(file, encoding="utf-8") as fh:
            target = fh.read().strip().removeprefix("gitdir: ")
    except (OSError, ValueError):
        return None
    return os.path.normpath(os.path.join(relative_to, target))


def _worktrees(repo_root: str) -> list[Worktree]:
    trees: list[Worktree] = []
    fields: dict[str, str] = {}
    for part in _git(["worktree", "list", "--porcelain", "-z"], repo_root).split("\0"):
        if part:
            key, _, value = part.partition(" ")
            fields[key] = value
            continue
        record, fields = fields, {}
        if "worktree" not in record:
            continue
        branch = record.get("branch")
        trees.append(
            Worktree(
                path=record["worktree"],
                head=record.get("HEAD"),
                branch=branch.removeprefix("refs/heads/") if branch else None,
                locked=record.get("locked"),
                prunable="prunable" in record,
                main=not trees,
            )
        )
    return trees


def _tracking(upstream: str, track: str) -> Tracking:
    if not upstream:
        return None, None, None, False
    if track == "gone":
        return upstream, None, None, True
    counts = dict(TRACK.findall(track))
    return upstream, int(counts.get("ahead", 0)), int(counts.get("behind", 0)), False


def _refs(
    repo_root: str, remotes: list[str]
) -> tuple[dict[str, str], dict[str, dict[str, str]], dict[str, Tracking]]:
    out = _git(
        [
            "for-each-ref",
            "--format=%(refname)%00%(objectname)%00%(upstream:short)%00%(upstream:track,nobracket)",
            "refs/heads",
            "refs/remotes",
        ],
        repo_root,
    )
    by_length = sorted(remotes, key=len, reverse=True)
    local: dict[str, str] = {}
    remote: dict[str, dict[str, str]] = {}
    tracking: dict[str, Tracking] = {}
    for line in out.splitlines():
        ref, sha, upstream, track = line.split("\x00")
        if ref.startswith("refs/heads/"):
            local[ref.removeprefix("refs/heads/")] = sha
            tracking[ref.removeprefix("refs/heads/")] = _tracking(upstream, track)
            continue
        rest = ref.removeprefix("refs/remotes/")
        owner = next((r for r in by_length if rest.startswith(r + "/")), None)
        if owner and rest[len(owner) + 1 :] != "HEAD":
            remote.setdefault(rest[len(owner) + 1 :], {})[owner] = sha
    return local, remote, tracking


def _submodules(path: str) -> set[str]:
    return {
        line.partition("\t")[2]
        for line in _git(["ls-files", "--stage", "-z"], path).split("\0")
        if line.startswith(f"{GITLINK} ")
    }


def _has_submodules(path: str) -> bool:
    return bool(_submodules(path))


def _beside_submodules(tree: str, modules: set[str]) -> tuple[str, list[str]]:
    """
    Args:
        tree: the worktree root.
        modules: the submodules in it.

    Returns:
        SUBMODULES with the number of changed paths beside them, and those.
    """
    own = [p for p in worktree_status(tree)[0] if p.rstrip("/") not in modules]
    return f"{SUBMODULES}; dirty: {len(own)} paths" if own else SUBMODULES, own


def _partly_read(tree: str) -> tuple[str, list[str]] | None:
    """
    Args:
        tree: the worktree root.

    Returns:
        Why git cannot tell every change in it, and the changed paths that are
        known; None when it can.
    """
    modules = _submodules(tree)
    unsafe = local_config(tree, FILTER_CONFIG)
    if modules:
        return (SUBMODULES, []) if unsafe else _beside_submodules(tree, modules)
    if unsafe:
        named = ", ".join(unsafe)
        return f"status skipped: {named} in the repository config", []
    return None


def _read_worktree(item: Item, checkout: bool) -> tuple[int, str | None, list[str]]:
    """
    Args:
        item: the item to read; its state is set, and its counts when all of
            its worktree can be read.
        checkout: whether its worktree is there.

    Returns:
        How many paths are changed, -1 when nobody can tell for all of them,
        then why, else None, and the changed paths that are known.
    """
    if item.worktree is None:
        return 0, None, []
    if not checkout:
        item.worktree_state = "missing"
        return 0, None, []
    try:
        partly = _partly_read(item.worktree)
        if partly:
            item.worktree_state = "changed"
            return -1, *partly
        paths, item.staged, item.unstaged, item.untracked = worktree_status(
            item.worktree
        )
    except GitRunError as exc:
        item.worktree_state = "changed"
        return -1, f"{STATUS_FAILED}: {_describe(exc)}", []
    item.worktree_state = "changed" if paths else "clean"
    return len(paths), None, paths
