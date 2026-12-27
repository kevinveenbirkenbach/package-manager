from __future__ import annotations

from collections.abc import Callable
from functools import partial

from pkgmgr.core.git.queries import (
    GitLatestSigningKeyQueryError,
    GitMissingPublicKeyError,
    get_head_commit,
    get_latest_signing_key,
)
from pkgmgr.core.repository.shipped_keys import keyring_with


def _pins(verified):
    """
    Args:
        verified: The "verified" entry of a repository: a mapping, or only the
            pinned commit.

    Returns:
        The pinned commit and the pinned key ids.
    """
    if isinstance(verified, dict):
        keys = verified.get("gpg_keys")
        return verified.get("commit"), [keys] if isinstance(keys, str) else keys
    return verified, None


def _pin_errors(commit, keys) -> list[str]:
    """
    Args:
        commit: The pinned commit.
        keys: The pinned key ids.

    Returns:
        Why the pins check nothing or cannot be checked.
    """
    if not commit and not keys:
        return ["The verified entry pins neither a commit nor a key in gpg_keys."]
    texts = isinstance(keys, list) and all(isinstance(key, str) for key in keys)
    if keys and not texts:
        return ["gpg_keys must be a list of key ids, each in quotes."]
    return []


def _commit_errors(expected, commit: str) -> list[str]:
    if not expected or commit == expected:
        return []
    if not commit:
        return [f"Expected commit: {expected}, but could not determine current commit."]
    return [f"Expected commit: {expected}, found: {commit}"]


def _key_errors(expected, key: str) -> list[str]:
    if not expected or (key and key in expected):
        return []
    if not key:
        return [f"Expected one of GPG keys: {expected}, but no signing key was found."]
    return [f"Expected one of GPG keys: {expected}, found: {key}"]


def _signing_key(read: Callable[..., str], expected) -> str:
    """
    Args:
        read: Reads the signature of a commit or tag, with the public keys of
            the directory gnupg_home if that is given.
        expected: The pinned key ids.

    Returns:
        The id of the key that signed it, "" if it is not signed; for a
        subkey of a pinned key, the pinned one. A pinned key the user does not
        have is taken from those pkgmgr brings along.

    Raises:
        GitLatestSigningKeyQueryError: The signature does not count.
    """
    try:
        return read()
    except GitMissingPublicKeyError as exc:
        if not expected or exc.key not in expected:
            raise
        with keyring_with(exc.key) as home:
            if home is None:
                raise
            return read(gnupg_home=home)


def _signature(repo_dir: str, commit: str, expected) -> tuple[str, list[str]]:
    """
    Args:
        repo_dir: Directory of the checkout.
        commit: The commit to check.
        expected: The pinned key ids.

    Returns:
        The id of the key that signed the commit, "" without a good signature, and
        why the signature is not one by a pinned key.
    """
    query = {"cwd": repo_dir, "commit": commit, "pinned": expected or ()}
    try:
        key = _signing_key(partial(get_latest_signing_key, **query), expected)
    except GitMissingPublicKeyError as exc:
        hint = f"If {exc.key} is a subkey of one of them, run 'gpg --import KEY.asc'."
        errors = [f"{error}. {hint}" for error in _key_errors(expected, exc.key)]
        return "", errors or [str(exc)]
    except GitLatestSigningKeyQueryError as exc:
        return "", [str(exc)]
    return key, _key_errors(expected, key)


def verify_repository(repo, repo_dir, commit=None):
    """
    Args:
        repo: Config entry of the repository; its "verified" entry holds the pins.
        repo_dir: Directory of the checkout.
        commit: Full hash of the commit to check, by default the checked-out one.

    Returns:
        Whether the commit matches the pins, the errors, its hash and the id of
        the key that signed it.
    """
    commit_hash = commit or get_head_commit(cwd=repo_dir) or ""
    verified = repo.get("verified")
    expected_commit, expected_keys = _pins(verified)
    if verified:
        errors = _pin_errors(expected_commit, expected_keys)
        if errors:
            return False, errors, commit_hash, ""
    errors = _commit_errors(expected_commit, commit_hash)
    signing_key, objections = _signature(repo_dir, commit_hash, expected_keys)
    if expected_keys:
        errors += objections
    return not errors, errors, commit_hash, signing_key
