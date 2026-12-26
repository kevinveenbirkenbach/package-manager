from __future__ import annotations

import shutil
import sys
from typing import Any

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.git.queries import get_head_commit
from pkgmgr.core.repository.signed_state import (
    SignedState,
    fetch_signed_state,
    followed_keys,
    newest_signed_state,
)
from pkgmgr.core.repository.verify import verify_repository

Repository = dict[str, Any]

MISSING = (
    "A signed version is missing: no pinned key signed a commit or a version tag of "
    "this branch. Its owner has to sign a version. --no-verification takes the "
    "newest commit as it is."
)


def _missing(repo: Repository, repo_dir: str, commit: str) -> list[str]:
    return [MISSING, *verify_repository(repo, repo_dir, commit)[1]]


def _commits(count: int) -> str:
    return f"{count} newer commit{'' if count == 1 else 's'}"


def _left_out(state: SignedState) -> str:
    if not state.left_out:
        return ""
    return (
        f" Left out: {_commits(state.left_out)} without a signature by a pinned key. "
        "They arrive with the next signed version."
    )


def _check_out(repo: Repository, repo_dir: str) -> SignedState:
    tip = get_head_commit(cwd=repo_dir) or ""
    state = fetch_signed_state(repo_dir, tip, followed_keys(repo))
    if state is None:
        raise GitRunError("\n".join(_missing(repo, repo_dir, tip)))
    run(["reset", "--hard", state.commit], cwd=repo_dir)
    return state


def check_out_signed(repo: Repository, identifier: str, repo_dir: str) -> bool:
    """
    Args:
        repo: the repository's config entry, which pins keys and no commit.
        identifier: its name for the output.
        repo_dir: its fresh clone, in which nothing is checked out yet.

    Returns:
        Whether the newest signed state is checked out now. If not, the reason is
        printed and the clone is deleted, so that the next run starts anew.
    """
    state = None
    try:
        state = _check_out(repo, repo_dir)
        print(f"[INFO] '{identifier}' is at {state.name()}.{_left_out(state)}")
    except GitBaseError as exc:
        print(
            f"[ERROR] '{identifier}' is not cloned. {exc}\n"
            "Nothing of it stays here, so run the command again after that is solved.",
            file=sys.stderr,
        )
    finally:
        if state is None:
            shutil.rmtree(repo_dir)
    return state is not None


def signed_incoming(
    repo: Repository, repo_dir: str, tips: list[str]
) -> tuple[list[str], list[str], str]:
    """
    Args:
        repo: the repository's config entry, which pins keys and no commit.
        repo_dir: its checkout.
        tips: the full hashes of the fetched commits.

    Returns:
        The commits to merge, none when the checkout has them; the objections to
        them, which are the fetched ones when no signed state exists; and what to
        tell the user.

    Raises:
        GitBaseError: git or gpg failed.
    """
    commits, notes = [], []
    for tip in tips:
        state = fetch_signed_state(repo_dir, tip, followed_keys(repo))
        if state is None:
            return tips, _missing(repo, repo_dir, tip), ""
        ahead = ["rev-list", "--max-count=1", state.commit, "^HEAD", "--"]
        if run(ahead, cwd=repo_dir):
            commits.append(state.commit)
            notes.append(f"Takes {state.name()}.{_left_out(state)}")
        else:
            notes.append(
                f"The checkout already has the newest signed state, {state.name()}, "
                f"and stays as it is.{_left_out(state)}"
            )
    return commits, [], " ".join(notes)


def checkout_errors(repo: Repository, repo_dir: str) -> list[str]:
    """
    Args:
        repo: the repository's config entry.
        repo_dir: its checkout.

    Returns:
        Why the checked-out commit is not what the entry pins, or, when it pins
        keys and no commit, why it is no signed state.

    Raises:
        GitNotRepositoryError: repo_dir is not inside a repository.
    """
    keys = followed_keys(repo)
    if not keys:
        return verify_repository(repo, repo_dir)[1]
    try:
        head = run(["rev-parse", "HEAD"], cwd=repo_dir)
        state = newest_signed_state(repo_dir, head, keys)
    except GitRunError as exc:
        return [str(exc)]
    if state is None:
        return _missing(repo, repo_dir, head)
    if not state.left_out:
        return []
    newer = (
        f"The newest signed state is {state.name()}, and the checkout has "
        f"{_commits(state.left_out)}. The next signed version brings it forward. "
        "--no-verification takes it as it is."
    )
    return [newer]
