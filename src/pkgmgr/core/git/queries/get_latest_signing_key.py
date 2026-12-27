from __future__ import annotations

import os
import subprocess
from collections.abc import Collection
from typing import NamedTuple

from pkgmgr.core.text import visible_lines

from ..errors import GitBaseError, GitNotRepositoryError, GitQueryError

KEY_ID_LENGTH = 16
GNUPG_STATUS = "[GNUPG:] "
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


class GitUnusableSignatureError(GitLatestSigningKeyQueryError):
    pass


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


class AnnotatedTag(NamedTuple):
    """
    Attributes:
      sha: The hash of the tag object.
      commit: The hash of the commit it points at.
      ref: The name under which the repository has it.
      name: The name inside the tag object, which a signature covers.
    """

    sha: str
    commit: str
    ref: str
    name: str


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


def _refuse_gpg_failure(complaints: str) -> None:
    if _looks_like_gpg_runtime_error(complaints):
        raise GitLatestSigningKeyQueryError(
            "Failed to query latest signing key.\n"
            f"STDERR:\n{visible_lines(complaints.strip())}"
        )


def _pinned_id(key: str, primary: str, pinned: Collection[str]) -> str:
    by_subkey = primary and key not in pinned and primary in pinned
    return primary if by_subkey else key


def _failure(result: subprocess.CompletedProcess[str], cwd: str) -> GitBaseError:
    command = " ".join(result.args)
    stdout = visible_lines(result.stdout.strip())
    stderr = visible_lines(result.stderr.strip())
    if _is_not_repository(stderr):
        return GitNotRepositoryError(
            f"Not a git repository: {cwd!r}\nCommand: {command}\nSTDERR:\n{stderr}"
        )
    return GitLatestSigningKeyQueryError(
        "Failed to query latest signing key.\n"
        f"Command: {command}\n"
        f"Exit code: {result.returncode}\n"
        f"STDOUT:\n{stdout}\n"
        f"STDERR:\n{stderr}"
    )


def _ask_git(
    cmd: list[str],
    cwd: str,
    gnupg_home: str | None,
    answers: Collection[int],
) -> subprocess.CompletedProcess[str]:
    """
    Args:
      cmd: The git command.
      cwd: Directory of the checkout.
      gnupg_home: The GnuPG directory with the public keys, or None.
      answers: The exit codes that are an answer and no failure.

    Returns:
      What git and gpg printed; bytes that are not UTF-8 are replaced.

    Raises:
      GitLatestSigningKeyQueryError: git failed.
      GitNotRepositoryError: cwd is not inside a repository.
    """
    try:
        result = subprocess.run(
            cmd,
            cwd=cwd,
            env={**os.environ, "GNUPGHOME": gnupg_home} if gnupg_home else None,
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        raise GitLatestSigningKeyQueryError(
            "Failed to query latest signing key.\n"
            f"Command: {' '.join(cmd)}\n"
            f"Reason: {exc}"
        ) from exc

    if result.returncode not in answers:
        raise _failure(result, cwd)
    return result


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
    cmd = ["git", "log", "-1", "--no-show-signature", "--format=%G? %GK %GP"]
    cmd += [commit, "--"] if commit else ["--"]
    result = _ask_git(cmd, cwd, gnupg_home, (0,))
    status, key, primary = [*result.stdout.strip().split(" "), "", ""][:3]
    if status in GOOD_SIGNATURES:
        return _pinned_id(key, primary[-KEY_ID_LENGTH:], pinned)
    if status == MISSING_PUBLIC_KEY:
        raise GitMissingPublicKeyError(key, commit)
    if status in UNUSABLE_SIGNATURES:
        raise GitUnusableSignatureError(
            UNUSABLE_SIGNATURES[status].format(key=key, commit=commit)
        )
    _refuse_gpg_failure(result.stderr)
    return ""


def get_tag_signing_key(
    *,
    cwd: str,
    tag: str,
    commit: str,
    gnupg_home: str | None = None,
    pinned: Collection[str] = (),
) -> str:
    """
    Args:
      cwd: Directory of the checkout.
      tag: The hash of the tag object.
      commit: The commit it points at, for the error.
      gnupg_home: The GnuPG directory with the public keys, by default the user's.
      pinned: The key ids that are accepted.

    Returns:
      The id of the GPG key with the only and good signature on the tag, as
      get_latest_signing_key gives it; "" without one.

    Raises:
      GitMissingPublicKeyError: gpg does not have the public key.
      GitLatestSigningKeyQueryError: git or gpg failed.
      GitNotRepositoryError: cwd is not inside a repository.
    """
    cmd = ["git", "verify-tag", "--raw", tag]
    result = _ask_git(cmd, cwd, gnupg_home, (0, 1))
    said: dict[str, list[list[str]]] = {}
    complaints = []
    for line in result.stderr.split("\n"):
        if line.startswith(GNUPG_STATUS):
            kind, *words = line[len(GNUPG_STATUS) :].split(" ")
            said.setdefault(kind, []).append(words)
        else:
            complaints.append(line)
    if "NO_PUBKEY" in said:
        raise GitMissingPublicKeyError(said["NO_PUBKEY"][0][0], commit)
    good, valid = said.get("GOODSIG", []), said.get("VALIDSIG", [])
    if result.returncode == 0 and len(good) == len(valid) == 1:
        return _pinned_id(good[0][0], valid[0][-1][-KEY_ID_LENGTH:], pinned)
    _refuse_gpg_failure("\n".join(complaints))
    return ""


def get_annotated_tags(*, cwd: str) -> list[AnnotatedTag]:
    """
    Args:
      cwd: Directory of the checkout.

    Returns:
      The annotated tags that point at a commit, the highest version first.

    Raises:
      GitLatestSigningKeyQueryError: git failed.
      GitNotRepositoryError: cwd is not inside a repository.
    """
    fields = "%(type) %(objectname) %(object) %(refname:strip=2) %(tag)"
    cmd = ["git", "for-each-ref", "--sort=-version:refname", f"--format={fields}"]
    listed = _ask_git([*cmd, "refs/tags"], cwd, None, (0,)).stdout
    rows = [line.split(" ", 4) for line in listed.split("\n")]
    return [AnnotatedTag(*row[1:]) for row in rows if row[0] == "commit"]
