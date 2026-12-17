from __future__ import annotations

import os

from pkgmgr.core.git.commands import (
    GitCommitError,
    GitPushUpstreamError,
    add_all,
    branch_move,
    commit,
    init,
    push_upstream,
)

from .marker import MARKER

DEFAULT_BRANCH = "main"


def _exclude_marker(repo_dir: str) -> None:
    """
    Args:
        repo_dir: a git work tree whose .git/info/exclude gains the marker.
    """
    info = os.path.join(repo_dir, ".git", "info")
    os.makedirs(info, exist_ok=True)
    path = os.path.join(info, "exclude")
    line = f"/{MARKER}"
    try:
        with open(path, encoding="utf-8") as handle:
            if line in handle.read().splitlines():
                return
    except FileNotFoundError:
        pass
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(f"\n{line}\n")


class GitBootstrapper:
    def init_repo(self, repo_dir: str, preview: bool) -> None:
        init(initial_branch=DEFAULT_BRANCH, cwd=repo_dir, preview=preview)
        if not preview:
            _exclude_marker(repo_dir)
        add_all(cwd=repo_dir, preview=preview)
        try:
            commit("Initial commit", cwd=repo_dir, preview=preview)
        except GitCommitError as exc:
            print(f"[WARN] Initial commit failed (continuing): {exc}")

    def push_default_branch(self, repo_dir: str, preview: bool) -> bool:
        """
        Args:
            repo_dir: the new repository.
            preview: print instead of pushing.

        Returns:
            False when the push failed, else True.
        """
        branch_move(DEFAULT_BRANCH, cwd=repo_dir, preview=preview)
        try:
            push_upstream("origin", DEFAULT_BRANCH, cwd=repo_dir, preview=preview)
        except GitPushUpstreamError as exc:
            print(f"[WARN] Push failed: {exc}")
            return False
        return True
