from __future__ import annotations

from pkgmgr.core.git.queries import (
    GitLatestSigningKeyQueryError,
    GitRemoteHeadCommitQueryError,
    get_head_commit,
    get_latest_signing_key,
    get_remote_head_commit,
)


def _query_commit(repo_dir: str, mode: str, verified: bool) -> tuple[str, list[str]]:
    """
    Args:
        repo_dir: the local repository.
        mode: "pull" asks the remote for its HEAD, else the local HEAD is read.
        verified: whether an expectation exists; without one no remote is asked.

    Returns:
        The commit, empty when unknown, and the error of a failed query.
    """
    if mode != "pull":
        return get_head_commit(cwd=repo_dir) or "", []
    if not verified:
        return "", []
    try:
        return get_remote_head_commit(cwd=repo_dir), []
    except GitRemoteHeadCommitQueryError as exc:
        return "", [str(exc)]


def _query_signing_key(repo_dir: str) -> tuple[str, list[str]]:
    try:
        return get_latest_signing_key(cwd=repo_dir), []
    except GitLatestSigningKeyQueryError as exc:
        return "", [str(exc)]


def verify_repository(repo, repo_dir, mode="local", no_verification=False):
    _ = no_verification

    verified_info = repo.get("verified")
    commit_hash, commit_errors = _query_commit(repo_dir, mode, bool(verified_info))
    signing_key, key_errors = _query_signing_key(repo_dir)

    if not verified_info:
        return True, [], commit_hash, signing_key

    expected_commit = None
    expected_gpg_keys = None
    if isinstance(verified_info, dict):
        expected_commit = verified_info.get("commit")
        expected_gpg_keys = verified_info.get("gpg_keys")
    else:
        expected_commit = verified_info

    error_details: list[str] = [*commit_errors, *key_errors]

    commit_ok = not expected_commit or commit_hash == expected_commit
    if not commit_ok:
        error_details.append(
            f"Expected commit: {expected_commit}, found: {commit_hash}"
            if commit_hash
            else f"Expected commit: {expected_commit}, but could not determine current commit."
        )

    key_ok = not expected_gpg_keys or bool(
        signing_key and signing_key in expected_gpg_keys
    )
    if not key_ok and signing_key:
        error_details.append(
            f"Expected one of GPG keys: {expected_gpg_keys}, found: {signing_key}"
        )
    elif not key_ok and not key_errors:
        error_details.append(
            f"Expected one of GPG keys: {expected_gpg_keys}, but no signing key was found."
        )

    return commit_ok and key_ok, error_details, commit_hash, signing_key
