from __future__ import annotations

import os

from pkgmgr.core.git import GitRunError, run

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


def _worktree_heads(repo_root: str, git_dirs: list[str]) -> dict[str, str]:
    heads: dict[str, str] = {}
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
            heads.setdefault(
                target.removeprefix("refs/heads/"), f"checked out in {git_dir}"
            )
    return heads


def _git_dirs(repo_root: str) -> list[str]:
    common = _common_dir(repo_root)
    base = os.path.join(common, "worktrees")
    entries = sorted(os.listdir(base)) if os.path.isdir(base) else []
    return [common, *(os.path.join(base, entry) for entry in entries)]


def _held_branches(repo_root: str) -> dict[str, str]:
    git_dirs = _git_dirs(repo_root)
    held: dict[str, str] = {}
    _symref_holds(repo_root, git_dirs, held)
    for branch, reason in _worktree_heads(repo_root, git_dirs).items():
        held.setdefault(branch, reason)
    for git_dir in git_dirs:
        _state_file_holds(git_dir, held)
    return held


def _symref_holds(repo_root: str, git_dirs: list[str], held: dict[str, str]) -> None:
    symrefs = _symbolic(repo_root, "refs", git_dirs[0])
    for git_dir in git_dirs[1:]:
        for ref, target in _symbolic(repo_root, "refs/worktree", git_dir).items():
            symrefs[f"worktrees/{os.path.basename(git_dir)}/{ref}"] = target
    for ref, target in symrefs.items():
        if target and ref.startswith("refs/heads/"):
            held.setdefault(
                ref.removeprefix("refs/heads/"), f"symbolic ref to {target}"
            )
        if target.startswith("refs/heads/"):
            held.setdefault(
                target.removeprefix("refs/heads/"), f"target of symbolic ref {ref}"
            )


def _state_file_holds(git_dir: str, held: dict[str, str]) -> None:
    for name, operation in HELD_FILES:
        try:
            with open(os.path.join(git_dir, name), encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except FileNotFoundError:
            continue
        for line in lines:
            ref = line.strip().removeprefix("ref: ")
            if ref.startswith("refs/heads/") or name == "BISECT_START":
                held.setdefault(
                    ref.removeprefix("refs/heads/"), f"{operation} in {git_dir}"
                )
