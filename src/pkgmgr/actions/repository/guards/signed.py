from __future__ import annotations

import shutil
import sys
from typing import Any

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.errors import GitBaseError
from pkgmgr.core.git.queries import get_head_commit
from pkgmgr.core.repository.signed_state import (
    SignedState,
    StepBackError,
    fetch_signed_state,
    followed_keys,
    newest_signed_state,
)
from pkgmgr.core.repository.verify import verify_repository

Repository = dict[str, Any]

MISSING = (
    "A signed version is missing: no pinned key signed a commit or a version tag of "
    "this branch. Its owner has to sign a version. Until then pkgmgr takes nothing of "
    "it, also not with --no-verification."
)


UNJUDGED = (
    "pkgmgr cannot tell whether a pinned key signed a version, so it takes nothing. "
)


class NoSignedStateError(GitRunError):
    pass


class UnjudgedError(NoSignedStateError):
    def __init__(self, reason: object) -> None:
        super().__init__(f"{UNJUDGED}{reason}")


class UnsignedExit(SystemExit):
    def __init__(self) -> None:
        super().__init__(1)


def refuse_other_history(repo_dir: str) -> None:
    """
    Args:
        repo_dir: the checkout of a repository that pins keys and no commit.

    Raises:
        UnjudgedError: git would read other commits there than the ones a key
            signed, or none.
    """
    try:
        inside = run(["rev-parse", "--show-prefix"], cwd=repo_dir)
        replaced = run(["for-each-ref", "--count=1", "refs/replace"], cwd=repo_dir)
    except GitBaseError as exc:
        raise UnjudgedError(exc) from exc
    if inside:
        raise UnjudgedError(f"{repo_dir} only lies inside another git repository.")
    if replaced:
        raise UnjudgedError(
            f"{repo_dir} has refs/replace, so git shows other files than the signed "
            "ones."
        )


def _judged(
    repo: Repository, repo_dir: str, commit: str, local: bool = False
) -> SignedState:
    """
    Args:
        repo: the repository's config entry, which pins keys and no commit.
        repo_dir: its checkout.
        commit: the newest commit to look at.
        local: fetch nothing, also when the checkout is shallow.

    Returns:
        The newest signed state.

    Raises:
        NoSignedStateError: there is none, or it would be a step back.
        UnjudgedError: git or gpg failed or may not look, so nobody can tell.
    """
    refuse_other_history(repo_dir)
    look = newest_signed_state if local else fetch_signed_state
    try:
        state = look(repo_dir, commit, followed_keys(repo))
        shallow = run(["rev-parse", "--is-shallow-repository"], cwd=repo_dir)
    except StepBackError as exc:
        raise NoSignedStateError(str(exc)) from exc
    except GitBaseError as exc:
        raise UnjudgedError(exc) from exc
    if state:
        return state
    if shallow == "true":
        raise UnjudgedError("The checkout is shallow, and a preview fetches nothing.")
    errors = verify_repository(repo, repo_dir, commit)[1]
    raise NoSignedStateError("\n".join([MISSING, *errors]))


def _commits(count: int) -> str:
    return f"{count} newer commit{'' if count == 1 else 's'}"


def _left_out(state: SignedState) -> str:
    if not state.left_out:
        return ""
    return (
        f" Left out: {_commits(state.left_out)} without a signature by a pinned key. "
        "They arrive with the next signed version."
    )


def _check_out(repo: Repository, repo_dir: str, newest: bool) -> str:
    """
    Args:
        repo: as check_out_signed takes it.
        repo_dir: as check_out_signed takes it.
        newest: as check_out_signed takes it.

    Returns:
        What is checked out now, for the output.
    """
    tip = get_head_commit(cwd=repo_dir) or ""
    state = _judged(repo, repo_dir, tip)
    run(["reset", "--hard", tip if newest else state.commit], cwd=repo_dir)
    if newest:
        return (
            f"{tip[:10]}, the newest commit, as --no-verification asks. The newest "
            f"signed state is {state.name()}."
        )
    return f"{state.name()}.{_left_out(state)}"


def check_out_signed(
    repo: Repository, identifier: str, repo_dir: str, newest: bool
) -> bool:
    """
    Args:
        repo: the repository's config entry, which pins keys and no commit.
        identifier: its name for the output.
        repo_dir: its fresh clone, in which nothing is checked out yet.
        newest: check out the newest commit, signed or not, when a signed state
            exists.

    Returns:
        Whether the commit is checked out now. If not, the reason is printed and
        the clone is deleted, so that the next run starts anew.

    Raises:
        NoSignedStateError: that is the reason.
    """
    state = None
    try:
        state = _check_out(repo, repo_dir, newest)
        print(f"[INFO] '{identifier}' is at {state}")
    except GitBaseError as exc:
        print(
            f"[ERROR] '{identifier}' is not cloned. {exc}\n"
            "Nothing of it stays here, so run the command again after that is solved.",
            file=sys.stderr,
        )
        if isinstance(exc, NoSignedStateError):
            raise
    finally:
        if state is None:
            shutil.rmtree(repo_dir)
    return state is not None


def _refuse_beside(repo_dir: str, tip: str, state: SignedState) -> None:
    """
    Args:
        repo_dir: the checkout.
        tip: the fetched commit of the branch.
        state: its newest signed state, which the checkout does not have.

    Raises:
        NoSignedStateError: the checkout has commits of the branch that the state
            lacks, so git would join both into something nobody signed.
    """
    beside = ["rev-list", "--count", "HEAD", f"^{state.commit}"]
    own = run([*beside, f"^{tip}", "--"], cwd=repo_dir)
    if run([*beside, "--"], cwd=repo_dir) != own:
        raise NoSignedStateError(
            f"The newest signed state is {state.name()}, and the checkout has newer "
            "commits of the branch that this state lacks, so nothing is merged. "
            "--no-verification takes the newest commit. The next version that is "
            "signed on the branch as it is now brings the checkout forward."
        )


def signed_incoming(
    repo: Repository, repo_dir: str, tips: list[str], newest: bool
) -> tuple[list[str], str]:
    """
    Args:
        repo: the repository's config entry, which pins keys and no commit.
        repo_dir: its checkout.
        tips: the full hashes of the fetched commits.
        newest: take these commits, signed or not, when a signed state exists.

    Returns:
        The commits to merge, none when the checkout has them, and what to tell
        the user.

    Raises:
        NoSignedStateError: no signed state exists, or it lacks commits of the
            branch that the checkout has.
        GitBaseError: git or gpg failed.
    """
    commits, notes = [], []
    for tip in tips:
        state = _judged(repo, repo_dir, tip)
        if newest:
            continue
        ahead = ["rev-list", "--max-count=1", state.commit, "^HEAD", "--"]
        if run(ahead, cwd=repo_dir):
            _refuse_beside(repo_dir, tip, state)
            commits.append(state.commit)
            notes.append(f"Takes {state.name()}.{_left_out(state)}")
        else:
            notes.append(
                f"The checkout already has the newest signed state, {state.name()}, "
                f"and stays as it is.{_left_out(state)}"
            )
    return tips if newest else commits, " ".join(notes)


def checkout_errors(repo: Repository, repo_dir: str, local: bool = False) -> list[str]:
    """
    Args:
        repo: the repository's config entry.
        repo_dir: its checkout.
        local: as _judged takes it.

    Returns:
        Why the checked-out commit is not what the entry pins, or, when it pins
        keys and no commit, why it is no signed state.

    Raises:
        GitNotRepositoryError: repo_dir is not inside a repository.
        NoSignedStateError: the entry pins keys and no commit, and none of the
            states below the checked-out commit is signed, or nobody can tell.
    """
    if not followed_keys(repo):
        return verify_repository(repo, repo_dir)[1]
    state = _judged(repo, repo_dir, "HEAD", local)
    if not state.left_out:
        return []
    newer = (
        f"The newest signed state is {state.name()}, and the checkout has "
        f"{_commits(state.left_out)}. The next signed version brings it forward. "
        "--no-verification takes it as it is."
    )
    return [newer]
