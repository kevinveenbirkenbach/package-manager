from __future__ import annotations

import os
import subprocess
from collections.abc import Collection

from ..errors import GitNotRepositoryError, GitQueryError

KEY_ID_LENGTH = 16
GOOD_SIGNATURES = ("G", "U")
MISSING_PUBLIC_KEY = "E"
UNUSABLE_SIGNATURES = {
    "B": (
        "The signature by key {key} does not match commit {commit}: the commit was "
        "changed after signing or carries a copied signature. Do not use it."
    ),
    MISSING_PUBLIC_KEY: (
        "The public key {key}, which signed commit {commit}, is not in the GnuPG "
        "keyring. Import it and try again: "
        "'curl https://github.com/<user>.gpg | gpg --import' for a GitHub user, "
        "'curl https://github.com/web-flow.gpg | gpg --import' for GitHub's own "
        "merge key."
    ),
    "X": (
        "The signature by key {key} on commit {commit} has expired. Ask its owner "
        "for a newly signed commit."
    ),
    "Y": (
        "Key {key}, which signed commit {commit}, has expired. Update it with "
        "'gpg --recv-keys {key}' if its owner extended it."
    ),
    "R": (
        "Key {key}, which signed commit {commit}, was revoked by its owner. Ask for "
        "a commit signed with a valid key."
    ),
}


class GitLatestSigningKeyQueryError(GitQueryError):
    """Raised when querying the latest commit signing key fails."""


class GitMissingPublicKeyError(GitLatestSigningKeyQueryError):
    """
    Raised when gpg does not have the public key a commit is signed with.

    Attributes:
      key: The ID the signature names; without the public key nothing proves it.
    """

    def __init__(self, key: str, commit: str) -> None:
        text = UNUSABLE_SIGNATURES[MISSING_PUBLIC_KEY]
        super().__init__(text.format(key=key, commit=commit))
        self.key = key


def _is_not_repository(stderr: str) -> bool:
    return "not a git repository" in (stderr or "").lower()


def _looks_like_gpg_runtime_error(stderr: str) -> bool:
    lowered = (stderr or "").lower()
    markers = (
        "cannot run gpg",
        "can't check signature",
        "no public key",
        "failed to create temporary file",
        "can't connect to the keyboxd",
        "error opening key db",
        "gpg failed",
        "no such file or directory",
    )
    return any(marker in lowered for marker in markers)


def _pinned_id(key: str, primary: str, pinned: Collection[str]) -> str:
    by_subkey = primary and key not in pinned and primary in pinned
    return primary if by_subkey else key


def _read_signature(cwd: str, commit: str, gnupg_home: str | None) -> tuple[str, str]:
    """
    Args:
      cwd: Directory of the checkout.
      commit: The commit to look at; "" stands for the checked-out one.
      gnupg_home: The GnuPG directory with the public keys, or None.

    Returns:
      The status of the signature with the ids of the key and of its primary
      key, and what git and gpg complained about.

    Raises:
      GitLatestSigningKeyQueryError: git failed.
      GitNotRepositoryError: cwd is not inside a repository.
    """
    cmd = ["git", "log", "-1", "--no-show-signature", "--format=%G? %GK %GP"]
    cmd += [commit, "--"] if commit else ["--"]
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            env={**os.environ, "GNUPGHOME": gnupg_home} if gnupg_home else None,
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise GitLatestSigningKeyQueryError(
            "Failed to query latest signing key.\n"
            f"Command: {' '.join(cmd)}\n"
            f"Reason: {exc}"
        ) from exc

    stdout = result.stdout.strip()
    stderr = result.stderr.strip()

    if result.returncode != 0:
        if _is_not_repository(stderr):
            raise GitNotRepositoryError(
                f"Not a git repository: {cwd!r}\n"
                f"Command: {' '.join(cmd)}\n"
                f"STDERR:\n{stderr}"
            )
        raise GitLatestSigningKeyQueryError(
            "Failed to query latest signing key.\n"
            f"Command: {' '.join(cmd)}\n"
            f"Exit code: {result.returncode}\n"
            f"STDOUT:\n{stdout}\n"
            f"STDERR:\n{stderr}"
        )
    return stdout, stderr


def get_latest_signing_key(
    *,
    cwd: str = ".",
    commit: str = "",
    gnupg_home: str | None = None,
    pinned: Collection[str] = (),
) -> str:
    """
    Return the ID of the GPG key with a good signature on a commit, via:

      git log -1 --format='%G? %GK %GP' <commit>

    Args:
      cwd: Directory of the checkout.
      commit: The commit to look at, by default the checked-out one.
      gnupg_home: The GnuPG directory with the public keys, by default the user's.
      pinned: The key ids that are accepted.

    Returns:
      The key id string (empty if the commit is not signed). For a subkey that
      is not pinned, but belongs to a pinned primary key, the id of that one.

    Raises:
      GitMissingPublicKeyError: gpg does not have the public key.
      GitLatestSigningKeyQueryError: The signature does not count, or git or gpg
        failed.
      GitNotRepositoryError: cwd is not inside a repository.
    """
    signature, complaints = _read_signature(cwd, commit, gnupg_home)
    status, key, primary = [*signature.split(" "), "", ""][:3]
    if status in GOOD_SIGNATURES:
        return _pinned_id(key, primary[-KEY_ID_LENGTH:], pinned)
    if status == MISSING_PUBLIC_KEY:
        raise GitMissingPublicKeyError(key, commit)
    if status in UNUSABLE_SIGNATURES:
        raise GitLatestSigningKeyQueryError(
            UNUSABLE_SIGNATURES[status].format(key=key, commit=commit)
        )
    if _looks_like_gpg_runtime_error(complaints):
        raise GitLatestSigningKeyQueryError(
            f"Failed to query latest signing key.\nSTDERR:\n{complaints}"
        )

    return ""
