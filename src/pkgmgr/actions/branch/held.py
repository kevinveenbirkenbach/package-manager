from __future__ import annotations

import os

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.errors import GitBaseError

HELD_FILES = (
    ("rebase-merge/head-name", "rebase in progress"),
    ("rebase-merge/update-refs", "rebase in progress"),
    ("rebase-apply/head-name", "rebase in progress"),
    ("BISECT_START", "bisect in progress"),
)


def _git(args: list[str], cwd: str) -> str:
    return run(args, cwd=cwd, scan=True)


def _common_dir(cwd: str) -> str:
    return _git(["rev-parse", "--path-format=absolute", "--git-common-dir"], cwd)


def _symbolic(repo_root: str, prefix: str, git_dir: str = "") -> dict[str, str]:
    args = ["for-each-ref", "--format=%(refname)%00%(symref)", prefix]
    out = _git([f"--git-dir={git_dir}", *args] if git_dir else args, repo_root)
    return dict(line.split("\x00", 1) for line in out.splitlines())


def checked_out_in(git_dir: str) -> str:
    return f"checked out in {git_dir}"


def _worktree_heads(
    repo_root: str, git_dirs: list[str], holds: dict[str, list[str]]
) -> None:
    for git_dir in git_dirs:
        try:
            target = _git(
                [f"--git-dir={git_dir}", "symbolic-ref", "--quiet", "HEAD"], repo_root
            )
        except GitRunError as exc:
            if exc.returncode == 1:
                continue
            raise
        if target.startswith("refs/heads/"):
            _hold(holds, target.removeprefix("refs/heads/"), checked_out_in(git_dir))


def _git_dirs(repo_root: str) -> list[str]:
    common = _common_dir(repo_root)
    base = os.path.join(common, "worktrees")
    entries = sorted(os.listdir(base)) if os.path.isdir(base) else []
    return [common, *(os.path.join(base, entry) for entry in entries)]


def _holds(repo_root: str) -> dict[str, list[str]]:
    """
    Args:
        repo_root: main worktree root of the repository.

    Returns:
        Per held branch every reason that holds it: symbolic refs first, then
        the worktree HEADs that check it out, then rebases and bisects.
    """
    git_dirs = _git_dirs(repo_root)
    holds: dict[str, list[str]] = {}
    _symref_holds(repo_root, git_dirs, holds)
    _worktree_heads(repo_root, git_dirs, holds)
    for git_dir in git_dirs:
        _state_file_holds(git_dir, holds)
    return holds


def holds_or_error(repo_root: str) -> dict[str, list[str]] | Exception:
    """
    Args:
        repo_root: main worktree root of the repository.

    Returns:
        What _holds reads, or the error that made the holds unreadable, so a
        cache around this call keeps a failed read too.
    """
    try:
        return _holds(repo_root)
    except (GitBaseError, OSError, ValueError) as exc:
        return exc


def _held_branches(repo_root: str) -> dict[str, str]:
    return {branch: reasons[0] for branch, reasons in _holds(repo_root).items()}


def foreign_hold(reasons: list[str], own_git_dir: str | None) -> str | None:
    """
    Args:
        reasons: what _holds gives for one branch.
        own_git_dir: the git dir of the linked worktree removed together
            with the branch, or None.

    Returns:
        The first reason other than that worktree checking the branch out,
        else None.
    """
    own = checked_out_in(own_git_dir) if own_git_dir else None
    return next((reason for reason in reasons if reason != own), None)


def _hold(holds: dict[str, list[str]], branch: str, reason: str) -> None:
    holds.setdefault(branch, []).append(reason)


def _symref_holds(
    repo_root: str, git_dirs: list[str], holds: dict[str, list[str]]
) -> None:
    symrefs = _symbolic(repo_root, "refs", git_dirs[0])
    for git_dir in git_dirs[1:]:
        for ref, target in _symbolic(repo_root, "refs/worktree", git_dir).items():
            symrefs[f"worktrees/{os.path.basename(git_dir)}/{ref}"] = target
    for ref, target in symrefs.items():
        if target and ref.startswith("refs/heads/"):
            _hold(holds, ref.removeprefix("refs/heads/"), f"symbolic ref to {target}")
        if target.startswith("refs/heads/"):
            _hold(
                holds,
                target.removeprefix("refs/heads/"),
                f"target of symbolic ref {ref}",
            )


def _state_file_holds(git_dir: str, holds: dict[str, list[str]]) -> None:
    for name, operation in HELD_FILES:
        try:
            with open(os.path.join(git_dir, name), encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            ref = line.strip().removeprefix("ref: ")
            if ref.startswith("refs/heads/") or name == "BISECT_START":
                _hold(
                    holds, ref.removeprefix("refs/heads/"), f"{operation} in {git_dir}"
                )
