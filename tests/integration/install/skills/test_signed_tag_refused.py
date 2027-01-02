from __future__ import annotations

import unittest
from pathlib import Path

from tests.integration.install.skills._refusals import (
    FRESH,
    LONG_AGO,
    RefusalCase,
)
from tests.support.gpg_sandbox import (
    gpg,
    gpg_home,
    make_key,
    make_key_with_subkey,
    needs_gpg,
)


@needs_gpg
class SignedTagTests(RefusalCase):
    CASE = "no signed version yet"

    def _tagged_by_leaver(self) -> tuple[str, str]:
        """
        Returns:
            The keyring of an owner who signed a version tag long ago, and the
            fingerprint of their key.
        """
        keyring = gpg_home(self.addCleanup)
        self._environ(GNUPGHOME=keyring)
        conf = Path(keyring, "gpg.conf")
        conf.write_text(LONG_AGO, encoding="utf-8")
        key, fingerprint = make_key(keyring, "leaver")
        self.entry["verified"] = {"gpg_keys": [key]}
        self.owner.commit("start")
        self.owner.tag("v1.0.0", key)
        self._publish()
        conf.unlink()
        return keyring, fingerprint

    def test_the_key_of_the_owner_expired(self) -> None:
        keyring, fingerprint = self._tagged_by_leaver()
        expire = ("--quick-set-expire", fingerprint, "20200102T000000")
        gpg(keyring, *f"--{LONG_AGO}".split(), *expire)

        self._refused(FRESH)

        self.assertIn("expired", self._pinned_key()[1])

    def test_the_key_of_the_owner_was_revoked(self) -> None:
        keyring, fingerprint = self._tagged_by_leaver()
        certificate = Path(keyring, "openpgp-revocs.d", f"{fingerprint}.rev")
        text = certificate.read_text(encoding="utf-8")
        gpg(keyring, "--import", stdin=text.replace(":-----", "-----"))

        self._refused(FRESH)

        self.assertIn("revoked", self._pinned_key()[1])

    def test_the_key_of_the_owner_is_not_here(self) -> None:
        self._release()
        pinned, subkey = make_key_with_subkey(self.keyring, "owner with a subkey")
        self.entry["verified"] = {"gpg_keys": [pinned]}
        self.owner.commit("next")
        self.owner.tag("v1.1.0", f"{subkey}!")
        self._publish()
        self._use_keyring()

        self._refused(FRESH)

        self.assertNotEqual(self._pinned_key()[0], 0)

    def test_somebody_else_signed_it(self) -> None:
        self.owner.commit("evil")
        self.owner.tag("v9.0.0", self.other)
        self._publish()

        self._refused(FRESH)

        code, listed = self._pinned_key()
        self.assertEqual((code, self.key in listed), (0, True))
        self.assertNotRegex(listed, "expired|revoked")


if __name__ == "__main__":
    unittest.main()
