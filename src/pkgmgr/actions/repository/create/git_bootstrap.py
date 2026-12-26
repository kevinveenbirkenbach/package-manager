from __future__ import annotations

import contextlib
import os

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.commands import (
    GitCommitError,
    GitPushUpstreamError,
    add_all,
    branch_move,
    commit,
    init,
    push_upstream,
)
from pkgmgr.core.git.queries import get_current_branch, get_head_commit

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
    with contextlib.suppress(FileNotFoundError), open(path, encoding="utf-8") as handle:
        if line in handle.read().splitlines():
            return
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(f"\n{line}\n")


def _staged(repo_dir: str) -> bool:
    """
    Args:
        repo_dir: the work tree.

    Returns:
        True when the index differs from HEAD, or holds any path before the
        first commit.
    """
    return bool(run(["diff", "--cached", "--name-only"], cwd=repo_dir))


def _branch_exists(repo_dir: str, branch: str) -> bool:
    """
    Args:
        repo_dir: the repository.
        branch: the local branch name.

    Returns:
        True when refs/heads/<branch> exists.
    """
    try:
        run(
            ["rev-parse", "--verify", "--quiet", f"refs/heads/{branch}"],
            cwd=repo_dir,
        )
    except GitRunError:
        return False
    return True


def refuse_wrong_checked_out_branch(repo_dir: str) -> None:
    """
    Args:
        repo_dir: a repository created or resumed by create.

    Raises:
        SystemExit: when main exists and another branch is checked out, or
            HEAD is detached, so resuming never renames that branch to main.
    """
    if not os.path.lexists(os.path.join(repo_dir, ".git")):
        return
    current = get_current_branch(cwd=repo_dir)
    if current is None or current == DEFAULT_BRANCH:
        return
    if not _branch_exists(repo_dir, DEFAULT_BRANCH):
        return
    checked_out = "detached HEAD" if current == "HEAD" else f"branch '{current}'"
    raise SystemExit(
        f"[ERROR] Cannot resume create in '{repo_dir}': {checked_out} is checked "
        f"out, not '{DEFAULT_BRANCH}'. Check out '{DEFAULT_BRANCH}' and run the "
        "same command again."
    )


class GitBootstrapper:
    def init_repo(self, repo_dir: str, preview: bool) -> bool:
        """
        Args:
            repo_dir: the new repository.
            preview: print instead of running git.

        Returns:
            False when the commit failed and left staged changes behind or no
            commit exists yet, else True; a retry with nothing new to commit
            on an existing HEAD returns True.
        """
        init(initial_branch=DEFAULT_BRANCH, cwd=repo_dir, preview=preview)
        if not preview:
            _exclude_marker(repo_dir)
        add_all(cwd=repo_dir, preview=preview)
        try:
            commit("Initial commit", cwd=repo_dir, preview=preview)
        except GitCommitError as exc:
            if _staged(repo_dir) or not get_head_commit(cwd=repo_dir):
                print(f"[WARN] Initial commit failed; nothing is committed yet: {exc}")
                return False
            print(f"[WARN] Initial commit failed (continuing): {exc}")
        return True

    def push_default_branch(self, repo_dir: str, preview: bool) -> bool:
        """
        Args:
            repo_dir: the new repository.
            preview: print instead of pushing.

        Returns:
            False when the push failed, else True.

        Raises:
            SystemExit: when main exists and another branch is checked out.
        """
        refuse_wrong_checked_out_branch(repo_dir)
        branch_move(DEFAULT_BRANCH, cwd=repo_dir, preview=preview)
        try:
            push_upstream("origin", DEFAULT_BRANCH, cwd=repo_dir, preview=preview)
        except GitPushUpstreamError as exc:
            print(f"[WARN] Push failed: {exc}")
            return False
        return True
