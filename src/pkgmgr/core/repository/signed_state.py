from __future__ import annotations

from collections.abc import Callable, Mapping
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
from pkgmgr.core.version.semver import SemVer, is_semver_tag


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


def _shared_version_tags(
    repo_dir: str, released: Mapping[str, str]
) -> list[AnnotatedTag]:
    """
    Args:
        repo_dir: Directory of the checkout.
        released: The tags of a server with the commits they mark.

    Returns:
        As _version_tags, without those that the server has not, or elsewhere.
    """
    tags = _version_tags(repo_dir)
    return [tag for tag in tags if released.get(tag.name) == tag.commit]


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


def _versions_on(released: Mapping[str, str], commits: set[str]) -> list[str]:
    """
    Args:
        released: The tags of a server with the commits they mark.
        commits: Some commits.

    Returns:
        The versions that mark one of these commits, the highest first.
    """
    marking = (tag for tag, commit in released.items() if commit in commits)
    return sorted(filter(is_semver_tag, marking), key=SemVer.parse, reverse=True)


def left_behind(
    repo_dir: str,
    before: str,
    tip: str,
    keys: list[str],
    released: Mapping[str, str] | None = None,
) -> list[str]:
    """
    Args:
        repo_dir: Directory of the checkout.
        before: A state of the main branch.
        tip: The commit of a version that was finished on a branch of its own.
        keys: The pinned key ids, none when nobody pinned one.
        released: The tags of the server with the commits they mark. Every version
            among them counts then, whoever signed it, and none that only the
            checkout has. Without them, the versions of the checkout count that
            one of the keys signed.

    Returns:
        The names of what the state contains and the tip does not: the newest
        signed state and every version that counts.

    Raises:
        GitBaseError: As _is_signed, or git could not list the commits or tags.
    """
    tags = (
        _version_tags(repo_dir)
        if released is None
        else _shared_version_tags(repo_dir, released)
    )
    state = _first_signed(repo_dir, before, keys, tags) if keys else None
    lost = set(run(["rev-list", before, f"^{tip}", "--"], cwd=repo_dir).split())
    names = []
    if state is not None and state.commit in lost:
        names.append(state.name())
        lost.remove(state.commit)
    if released is not None:
        return names + _versions_on(released, lost)
    return names + [
        tag.name
        for tag in tags
        if tag.commit in lost and _is_tag_signed(repo_dir, tag, keys)
    ]


def _before_merge(repo_dir: str, commit: str, merged: str) -> str:
    """
    Args:
        repo_dir: Directory of the checkout.
        commit: The newest commit of the branch.
        merged: A commit that a merge brought into it.

    Returns:
        The last state of the branch without that commit.
    """
    path = ["rev-list", "--ancestry-path", commit, f"^{merged}", "--"]
    after = set(run(path, cwd=repo_dir).split())
    states = run(["rev-list", "--first-parent", commit, "--"], cwd=repo_dir)
    return next(state for state in states.split() if state not in after)


def _with_merged_version(
    repo_dir: str,
    commit: str,
    keys: list[str],
    tags: list[AnnotatedTag],
    state: SignedState | None,
) -> SignedState | None:
    """
    Args:
        repo_dir: As newest_signed_state takes it.
        commit: As newest_signed_state takes it.
        keys: As newest_signed_state takes it.
        tags: What _version_tags gives.
        state: What _first_signed found.

    Returns:
        The highest signed version that a merge above the state brings in, when
        it goes on from the state, as a release that was finished on a branch of
        its own does; else the state.

    Raises:
        StepBackError: That version lacks commits of the state, or a signed
            version that the branch had before the merge, so it would be a step
            back.
        GitBaseError: As newest_signed_state.
    """
    kept: set[str] = set()
    if state is not None:
        kept.update(run(["rev-list", state.commit, "--"], cwd=repo_dir).split())
    known = set(run(["rev-list", commit, "--"], cwd=repo_dir).split())
    for tag in tags:
        if tag.commit not in known or not _is_tag_signed(repo_dir, tag, keys):
            continue
        if tag.commit in kept:
            return state
        before = _before_merge(repo_dir, commit, tag.commit)
        lacking = left_behind(repo_dir, before, tag.commit, keys)
        if lacking:
            raise StepBackError(
                f"A merge brought in {tag.name}, the highest signed version, which "
                f"lacks commits of {', '.join(lacking)} that the branch had before. "
                "Taking one of them would be a step back, so pkgmgr takes nothing, "
                "also not with --no-verification. The owner has to sign a version of "
                "the branch as it is now."
            )
        newer = ["--count", "--first-parent", commit, f"^{tag.commit}", "--"]
        count = int(run(["rev-list", *newer], cwd=repo_dir))
        return SignedState(tag.commit, count, tag.name)
    return state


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
        former states of the branch, or a higher signed version that goes on from
        it and was merged later; None when nothing of that counts. The search
        ends there, so gpg reads no older commit signature.

    Raises:
        GitBaseError: As _is_signed and _with_merged_version, or git could not
            list the commits or tags.
    """
    if not commit:
        return None
    tags = _version_tags(repo_dir)
    state = _first_signed(repo_dir, commit, keys, tags)
    if state is not None and not state.left_out:
        return state
    return _with_merged_version(repo_dir, commit, keys, tags, state)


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
    shallow = run(["rev-parse", "--is-shallow-repository"], cwd=repo_dir) == "true"
    try:
        state = newest_signed_state(repo_dir, commit, keys)
    except StepBackError:
        if not shallow:
            raise
    else:
        if not shallow or (state is not None and not state.left_out):
            return state
    run(["fetch", "--unshallow"], cwd=repo_dir)
    return newest_signed_state(repo_dir, commit, keys)
