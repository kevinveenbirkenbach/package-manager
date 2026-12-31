from __future__ import annotations

import os
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path

from tests.support.git_sandbox import git
from tests.support.programs import needs_programs

needs_gpg = needs_programs("gpg", "gpgconf")


def gpg(home: str, *args: str, stdin: str | None = None) -> str:
    """
    Args:
        home: the GNUPGHOME to work in.
        args: the gpg arguments.
        stdin: the text gpg reads, such as a key to import.

    Returns:
        The standard output.
    """
    return subprocess.run(
        ["gpg", "--batch", *args],
        env={**os.environ, "GNUPGHOME": home},
        input=stdin,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def gpg_home(add_cleanup: Callable[..., object]) -> str:
    """
    Args:
        add_cleanup: registers what stops the agent and deletes the keyring.

    Returns:
        A fresh GNUPGHOME directly below /tmp, because the path of the agent's
        socket is limited to about 100 characters.
    """
    scratch = tempfile.TemporaryDirectory(prefix="g", dir="/tmp")
    add_cleanup(scratch.cleanup)
    add_cleanup(
        subprocess.run,
        ["gpgconf", "--kill", "all"],
        env={**os.environ, "GNUPGHOME": scratch.name},
        check=False,
    )
    return scratch.name


def make_key(home: str, name: str) -> tuple[str, str]:
    """
    Args:
        home: the GNUPGHOME that gets the key.
        name: an invented owner.

    Returns:
        The ID and the fingerprint of a new signing key without a passphrase.
    """
    user = f"{name}@invalid"
    gpg(
        home,
        "--passphrase",
        "",
        "--quick-gen-key",
        f"{name} <{user}>",
        "ed25519",
        "sign",
        "never",
    )
    rows = [
        line.split(":")
        for line in gpg(home, "--with-colons", "--list-secret-keys", user).splitlines()
    ]
    key_id = next(row[4] for row in rows if row[0] == "sec")
    fingerprint = next(row[9] for row in rows if row[0] == "fpr")
    return key_id, fingerprint


def make_key_with_subkey(home: str, name: str) -> tuple[str, str]:
    """
    Args:
        home: the GNUPGHOME that gets the key.
        name: an invented owner.

    Returns:
        The ID of a new primary key and that of its subkey; both can sign.
    """
    primary, fingerprint = make_key(home, name)
    add = ("--passphrase", "", "--quick-add-key", fingerprint)
    gpg(home, *add, "ed25519", "sign", "never")
    listed = gpg(home, "--with-colons", "--list-secret-keys", primary)
    rows = [line.split(":") for line in listed.splitlines()]
    return primary, next(row[4] for row in rows if row[0] == "ssb")


class SignedHistory:
    """
    Attributes:
        repo: the working copy of the owner, on the branch `main`.
    """

    def __init__(self, repo: str) -> None:
        self.repo = repo
        os.makedirs(repo)
        git(repo, "init", "-b", "main")

    def commit(self, name: str, key: str = "") -> str:
        """
        Args:
            name: the message, and the content of the file `state`.
            key: the ID of the key that signs, "" for an unsigned commit.

        Returns:
            The hash of the new commit.
        """
        Path(self.repo, "state").write_text(f"{name}\n", encoding="utf-8")
        git(self.repo, "add", "--all")
        git(self.repo, "commit", "-m", name, *([f"-S{key}"] if key else []))
        return git(self.repo, "rev-parse", "HEAD")

    def merge(self, name: str, key: str = "") -> str:
        """
        Args:
            name: the branch, and its only commit.
            key: the ID of the key that signs that commit.

        Returns:
            The hash of the merge, which the server makes and the owner does not
            sign.
        """
        git(self.repo, "checkout", "-b", name)
        self.commit(name, key)
        git(self.repo, "checkout", "main")
        return self.join(name)

    def finish_apart(self, name: str, start: str, version: str, key: str) -> str:
        """
        Args:
            name: a new branch, with one commit that changes no file.
            start: where it begins.
            version: the tag of that commit.
            key: the ID of the key that signs the tag.

        Returns:
            The hash of the commit; main is checked out again.
        """
        git(self.repo, "checkout", "-b", name, start)
        git(self.repo, "commit", "--allow-empty", "-m", name)
        self.tag(version, key)
        git(self.repo, "checkout", "main")
        return git(self.repo, "rev-parse", name)

    def join(self, branch: str) -> str:
        """
        Returns:
            The hash of the unsigned merge that brings the branch into main.
        """
        git(self.repo, "merge", "--no-ff", "-m", f"Merge {branch}", branch)
        return git(self.repo, "rev-parse", "HEAD")

    def tag(self, name: str, key: str, *commit: str) -> str:
        """
        Args:
            name: the tag.
            key: the ID of the key that signs it.
            commit: what it points at, nothing for HEAD.

        Returns:
            The hash of the tag object.
        """
        git(self.repo, "tag", "-u", key, "-m", name, name, *commit)
        return git(self.repo, "rev-parse", f"refs/tags/{name}")

    def point(self, name: str, sha: str) -> None:
        """
        Args:
            name: a tag, also one that `git tag` refuses.
            sha: the object it gets, as a server can do without the owner.
        """
        git(self.repo, "update-ref", f"refs/tags/{name}", sha)
