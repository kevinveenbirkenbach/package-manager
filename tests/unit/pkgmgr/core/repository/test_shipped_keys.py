from __future__ import annotations

import os
import subprocess
import unittest
from importlib import resources
from pathlib import Path

import yaml

from pkgmgr.core.repository.shipped_keys import keyring_with
from pkgmgr.core.repository.verify import verify_repository
from tests.support.git_sandbox import git, isolated_root
from tests.support.gpg_sandbox import gpg, gpg_home, needs_gpg
from tests.support.signed_commits import SIGNED_COMMITS


def pinned_by_default() -> set[str]:
    file = resources.files("pkgmgr.config") / "defaults.yaml"
    entries = yaml.safe_load(file.read_text(encoding="utf-8"))["repositories"]
    pins = [entry.get("verified", {}).get("gpg_keys", []) for entry in entries]
    return {key for keys in pins for key in keys}


@needs_gpg
class ShippedKeysTests(unittest.TestCase):
    def setUp(self) -> None:
        self.keyring = gpg_home(self.addCleanup)
        root = isolated_root(self, {"GNUPGHOME": self.keyring})
        self.repo = os.path.join(root, "repo")
        git(root, "init", self.repo)

    def _write(self, raw: str) -> str:
        sha = subprocess.run(
            ["git", "hash-object", "-t", "commit", "-w", "--stdin"],
            cwd=self.repo,
            input=raw,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
        Path(self.repo, ".git", "shallow").write_text(f"{sha}\n", encoding="ascii")
        return sha

    def _verify(self, commit: str, pin: str) -> tuple[bool, str]:
        pins = {"verified": {"gpg_keys": [pin]}}
        ok, errors, _commit, _key = verify_repository(pins, self.repo, commit=commit)
        return ok, " ".join(errors)

    def test_every_key_the_default_repositories_pin_comes_along(self) -> None:
        pins = pinned_by_default()
        self.assertEqual(pins, set(SIGNED_COMMITS))

        for key in pins:
            with self.subTest(key=key), keyring_with(key) as home:
                listed = gpg(str(home), "--with-colons", "--list-keys").splitlines()
                rows = [line.split(":") for line in listed]
                self.assertEqual([row[4] for row in rows if row[0] == "pub"], [key])

    def test_a_host_without_a_key_accepts_the_default_repositories(self) -> None:
        for key, commit in SIGNED_COMMITS.items():
            with self.subTest(key=key):
                self.assertEqual(self._write(commit.raw()), commit.sha)

                self.assertEqual(self._verify(commit.sha, key), (True, ""))

        self.assertEqual(gpg(self.keyring, "--list-keys"), "")

    def test_a_changed_commit_fails(self) -> None:
        for key, commit in SIGNED_COMMITS.items():
            with self.subTest(key=key):
                forged = self._write(commit.raw() + "and more\n")

                ok, errors = self._verify(forged, key)

                self.assertFalse(ok)
                self.assertIn("does not match", errors)

    def test_a_key_the_repository_does_not_pin_fails(self) -> None:
        for key, commit in SIGNED_COMMITS.items():
            with self.subTest(key=key):
                self._write(commit.raw())
                other = next(pin for pin in SIGNED_COMMITS if pin != key)

                ok, errors = self._verify(commit.sha, other)

                self.assertFalse(ok)
                self.assertIn(f"found: {key}", errors)
                self.assertNotIn("Import", errors)


if __name__ == "__main__":
    unittest.main()
