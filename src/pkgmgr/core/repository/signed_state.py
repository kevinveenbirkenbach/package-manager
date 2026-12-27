from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any, NamedTuple

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.queries import (
    GitMissingPublicKeyError,
    get_annotated_tags,
    get_latest_signing_key,
    get_tag_signing_key,
)
from pkgmgr.core.git.queries.get_latest_signing_key import (
    AnnotatedTag,
    GitUnusableSignatureError,
)
from pkgmgr.core.repository.verify import (
    _key_errors,
    _pin_errors,
    _pins,
    _signing_key,
)
from pkgmgr.core.version.semver import is_semver_tag


class StepBackError(GitRunError):
    pass


class SignedState(NamedTuple):
    """
    Attributes:
        commit: The full hash of the commit.
        left_out: How many newer commits of the branch do not count.
        version: The signed tag that makes it count, "" when its own signature
            does.
    """

    commit: str
    left_out: int
    version: str = ""

    def name(self) -> str:
        short = self.commit[:10]
        return f"{self.version} ({short})" if self.version else short


def followed_keys(repo: dict[str, Any]) -> list[str]:
    """
    Args:
        repo: Config entry of the repository.

    Returns:
        The pinned key ids when the entry pins keys and no commit, so that its
        newest signed state is taken; else none.
    """
    commit, keys = _pins(repo.get("verified"))
    return [] if commit or _pin_errors(commit, keys) else keys


def _version_tags(repo_dir: str) -> list[AnnotatedTag]:
    """
    Args:
        repo_dir: Directory of the checkout.

    Returns:
        The annotated tags that carry the same exact version inside and outside,
        the highest version first.
    """
    return [
        tag
        for tag in get_annotated_tags(cwd=repo_dir)
        if tag.name == tag.ref and tag.name.startswith("v") and is_semver_tag(tag.name)
    ]


def _is_signed(read: Callable[..., str], keys: list[str]) -> bool:
    """
    Args:
        read: Reads the signature, as _signing_key takes it.
        keys: The pinned key ids.

    Returns:
        Whether a pinned key made it and it is good.

    Raises:
        GitLatestSigningKeyQueryError: The public key of a pinned key is missing,
            or git or gpg failed, so nobody can tell.
    """
    try:
        return not _key_errors(keys, _signing_key(read, keys))
    except GitMissingPublicKeyError as exc:
        if exc.key in keys:
            raise
    except GitUnusableSignatureError:
        pass
    return False


def _is_tag_signed(repo_dir: str, tag: AnnotatedTag, keys: list[str]) -> bool:
    query = {"cwd": repo_dir, "commit": tag.commit, "pinned": keys}
    return _is_signed(partial(get_tag_signing_key, tag=tag.sha, **query), keys)


def _first_signed(
    repo_dir: str, commit: str, keys: list[str], tags: list[AnnotatedTag]
) -> SignedState | None:
    by_commit: dict[str, list[AnnotatedTag]] = {}
    for tag in tags:
        by_commit.setdefault(tag.commit, []).append(tag)
    listed = run(["rev-list", "--first-parent", commit, "--"], cwd=repo_dir)
    for left_out, sha in enumerate(listed.split()):
        for tag in by_commit.get(sha, []):
            if _is_tag_signed(repo_dir, tag, keys):
                return SignedState(sha, left_out, tag.name)
        query = {"cwd": repo_dir, "commit": sha, "pinned": keys}
        if _is_signed(partial(get_latest_signing_key, **query), keys):
            return SignedState(sha, left_out)
    return None


def _refuse_step_back(
    repo_dir: str,
    commit: str,
    keys: list[str],
    tags: list[AnnotatedTag],
    state: SignedState,
) -> None:
    """
    Args:
        repo_dir: As newest_signed_state takes it.
        commit: As newest_signed_state takes it.
        keys: As newest_signed_state takes it.
        tags: What _version_tags gives.
        state: What _first_signed found.

    Raises:
        StepBackError: The highest signed version in the history of the commit is
            not in the history of the state, as after a merge that names an old
            version as its first parent.
        GitBaseError: As newest_signed_state.
    """
    kept = set(run(["rev-list", state.commit, "--"], cwd=repo_dir).split())
    beyond = ["rev-list", commit, f"^{state.commit}", "--"]
    left_out = set(run(beyond, cwd=repo_dir).split())
    for tag in tags:
        if tag.commit in kept | left_out and _is_tag_signed(repo_dir, tag, keys):
            if tag.commit in kept:
                return
            raise StepBackError(
                f"The newest signed state is {state.name()}, but a merge above it "
                f"brings in the higher signed version {tag.name}. Taking the state "
                "would be a step back, so pkgmgr takes nothing, also not with "
                "--no-verification. The owner has to sign a version of the branch "
                "as it is now."
            )


def newest_signed_state(
    repo_dir: str, commit: str, keys: list[str]
) -> SignedState | None:
    """
    Args:
        repo_dir: Directory of the checkout.
        commit: The newest commit to look at, "" when there is none.
        keys: The pinned key ids.

    Returns:
        The first commit that counts among this one and its first parents, the
        former states of the branch; None when none counts. The search ends
        there, so gpg reads no older commit signature.

    Raises:
        GitBaseError: As _is_signed and _refuse_step_back, or git could not list
            the commits or tags.
    """
    if not commit:
        return None
    tags = _version_tags(repo_dir)
    state = _first_signed(repo_dir, commit, keys, tags)
    if state is not None and state.left_out:
        _refuse_step_back(repo_dir, commit, keys, tags, state)
    return state


def fetch_signed_state(
    repo_dir: str, commit: str, keys: list[str]
) -> SignedState | None:
    """
    Args:
        repo_dir: As newest_signed_state takes it.
        commit: As newest_signed_state takes it.
        keys: As newest_signed_state takes it.

    Returns:
        As newest_signed_state. A shallow checkout gets the rest of its history
        and tags first, unless the commit itself counts.

    Raises:
        GitBaseError: As newest_signed_state, or the fetch failed.
    """
    state = newest_signed_state(repo_dir, commit, keys)
    if state is not None and not state.left_out:
        return state
    if run(["rev-parse", "--is-shallow-repository"], cwd=repo_dir) != "true":
        return state
    run(["fetch", "--unshallow"], cwd=repo_dir)
    return newest_signed_state(repo_dir, commit, keys)
