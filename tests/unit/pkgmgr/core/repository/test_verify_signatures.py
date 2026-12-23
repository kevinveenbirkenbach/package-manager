from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.repository.verify import verify_repository
from tests.support.git_sandbox import git, isolated_root
from tests.support.gpg_sandbox import gpg, gpg_home, make_key, needs_gpg


@needs_gpg
class SignedCommitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.keyring = gpg_home(cls.addClassCleanup)
        cls.key, _ = make_key(cls.keyring, "signer")

    def setUp(self) -> None:
        self.root = isolated_root(self, {"GNUPGHOME": self.keyring})
        self.repo = os.path.join(self.root, "repo")
        git(self.root, "init", "-b", "main", self.repo)
        self._commit("good", self.key)

    def _commit(self, content: str, key: str | None) -> None:
        Path(self.repo, "file").write_text(content, encoding="utf-8")
        git(self.repo, "add", "file")
        git(self.repo, "commit", "-m", content, *([f"-S{key}"] if key else []))

    def _forge(self) -> str:
        signed = git(self.repo, "cat-file", "commit", "HEAD")
        Path(self.repo, "file").write_text("evil", encoding="utf-8")
        git(self.repo, "add", "file")
        tree = git(self.repo, "write-tree")
        forged = f"tree {tree}\n" + signed.partition("\n")[2] + "\n"
        return subprocess.run(
            ["git", "hash-object", "-t", "commit", "-w", "--stdin"],
            cwd=self.repo,
            input=forged,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def _other_keyring(self) -> None:
        other = gpg_home(self.addCleanup)
        environ = patch.dict(os.environ, {"GNUPGHOME": other})
        environ.start()
        self.addCleanup(environ.stop)
        self.other = other

    def _verify(self, key: str | None = None) -> tuple[bool, str]:
        pins = {"verified": {"gpg_keys": [key or self.key]}}
        ok, errors, _commit, _key = verify_repository(pins, self.repo)
        return ok, " ".join(errors)

    def test_a_signature_by_the_pinned_key_passes(self) -> None:
        self.assertEqual(self._verify(), (True, ""))

    def test_a_key_written_as_text_pins_that_key_and_no_part_of_it(self) -> None:
        for key, matches in ((self.key, True), (f"0000{self.key}", False)):
            with self.subTest(key=key):
                pins = {"verified": {"gpg_keys": key}}
                self.assertEqual(verify_repository(pins, self.repo)[0], matches)

    def test_a_signature_by_a_subkey_counts_for_its_primary_key_too(self) -> None:
        primary, fingerprint = make_key(self.keyring, "traveller")
        add = ("--passphrase", "", "--quick-add-key", fingerprint)
        gpg(self.keyring, *add, "ed25519", "sign", "never")
        listed = gpg(self.keyring, "--with-colons", "--list-secret-keys", primary)
        rows = [line.split(":") for line in listed.splitlines()]
        subkey = next(row[4] for row in rows if row[0] == "ssb")
        self._commit("by the subkey", f"{subkey}!")

        self.assertEqual(self._verify(primary), (True, ""))
        self.assertEqual(self._verify(subkey), (True, ""))
        ok, errors = self._verify()
        self.assertFalse(ok)
        self.assertIn(subkey, errors)

    def test_the_users_log_settings_do_not_disturb_the_check(self) -> None:
        git(self.repo, "config", "log.showSignature", "true")

        self.assertEqual(self._verify(), (True, ""))

    def test_a_file_named_like_the_commit_does_not_disturb_the_check(self) -> None:
        Path(self.repo, "HEAD").touch()

        self.assertEqual(self._verify(), (True, ""))

    def test_a_signature_copied_onto_other_content_fails(self) -> None:
        git(self.repo, "checkout", "--force", self._forge())
        self.assertEqual(Path(self.repo, "file").read_text(encoding="utf-8"), "evil")

        ok, errors = self._verify()

        self.assertFalse(ok)
        self.assertIn("does not match", errors)

    def test_a_missing_public_key_fails_and_the_error_tells_how_to_import_it(
        self,
    ) -> None:
        self._other_keyring()

        ok, errors = self._verify()

        self.assertFalse(ok)
        self.assertIn(self.key, errors)
        self.assertIn("gpg --import", errors)

    def test_a_copied_signature_fails_without_the_public_key_too(self) -> None:
        git(self.repo, "checkout", "--force", self._forge())
        self._other_keyring()

        self.assertFalse(self._verify()[0])

    def test_an_imported_key_without_a_trust_setting_passes(self) -> None:
        public = gpg(self.keyring, "--armor", "--export", self.key)
        self._other_keyring()
        gpg(self.other, "--import", stdin=public)

        self.assertEqual(self._verify(), (True, ""))

    def test_an_unsigned_commit_fails(self) -> None:
        self._commit("unsigned", None)

        ok, errors = self._verify()

        self.assertFalse(ok)
        self.assertIn("no signing key was found", errors)

    def test_a_revoked_key_fails(self) -> None:
        self._other_keyring()
        key, fingerprint = make_key(self.other, "leaver")
        self._commit("by the leaver", key)
        self.assertEqual(self._verify(key), (True, ""))
        certificate = Path(self.other, "openpgp-revocs.d", f"{fingerprint}.rev")
        gpg(
            self.other,
            "--import",
            stdin=certificate.read_text(encoding="utf-8").replace(":-----", "-----"),
        )

        ok, errors = self._verify(key)

        self.assertFalse(ok)
        self.assertIn("revoked", errors)


if __name__ == "__main__":
    unittest.main()
