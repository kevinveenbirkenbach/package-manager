import unittest
from unittest.mock import patch

from pkgmgr.core.git.errors import GitNotRepositoryError
from pkgmgr.core.git.queries.get_latest_signing_key import GitLatestSigningKeyQueryError
from pkgmgr.core.repository.verify import verify_repository


class TestVerifyRepository(unittest.TestCase):
    def test_no_verified_info_returns_ok_and_best_effort_values(self) -> None:
        repo = {"id": "demo"}  # no "verified"
        with (
            patch(
                "pkgmgr.core.repository.verify.get_head_commit", return_value="deadbeef"
            ),
            patch(
                "pkgmgr.core.repository.verify.get_latest_signing_key",
                return_value="KEYID",
            ),
        ):
            ok, errors, commit, key = verify_repository(repo, "/tmp/repo")
        self.assertTrue(ok)
        self.assertEqual(errors, [])
        self.assertEqual(commit, "deadbeef")
        self.assertEqual(key, "KEYID")

    def test_best_effort_swallows_query_errors_when_no_verified_info(self) -> None:
        repo = {"id": "demo"}
        with (
            patch(
                "pkgmgr.core.repository.verify.get_head_commit",
                return_value=None,
            ),
            patch(
                "pkgmgr.core.repository.verify.get_latest_signing_key",
                side_effect=GitLatestSigningKeyQueryError("fail signing key"),
            ),
        ):
            ok, errors, commit, key = verify_repository(repo, "/tmp/repo")
        self.assertTrue(ok)
        self.assertEqual(errors, [])
        self.assertEqual(commit, "")
        self.assertEqual(key, "")

    def test_verified_commit_mismatch_fails(self) -> None:
        repo = {"verified": {"commit": "expected", "gpg_keys": None}}
        with (
            patch(
                "pkgmgr.core.repository.verify.get_head_commit", return_value="actual"
            ),
            patch(
                "pkgmgr.core.repository.verify.get_latest_signing_key",
                return_value="",
            ),
        ):
            ok, errors, commit, key = verify_repository(repo, "/tmp/repo")

        self.assertFalse(ok)
        self.assertIn("Expected commit: expected, found: actual", errors)
        self.assertEqual(commit, "actual")
        self.assertEqual(key, "")

    def test_verified_gpg_key_missing_fails(self) -> None:
        for keys in (["ABC"], "ABC"):
            repo = {"verified": {"commit": None, "gpg_keys": keys}}
            with (
                self.subTest(keys=keys),
                patch("pkgmgr.core.repository.verify.get_head_commit", return_value=""),
                patch(
                    "pkgmgr.core.repository.verify.get_latest_signing_key",
                    return_value="",
                ),
            ):
                ok, errors, commit, key = verify_repository(repo, "/tmp/repo")

                self.assertFalse(ok)
                self.assertTrue(any("no signing key was found" in e for e in errors))
                self.assertEqual(commit, "")
                self.assertEqual(key, "")

    def test_verified_gpg_query_error_does_not_add_missing_key_fallback(self) -> None:
        repo = {"verified": {"commit": None, "gpg_keys": ["ABC"]}}
        with (
            patch("pkgmgr.core.repository.verify.get_head_commit", return_value=""),
            patch(
                "pkgmgr.core.repository.verify.get_latest_signing_key",
                side_effect=GitLatestSigningKeyQueryError("cannot run gpg"),
            ),
        ):
            ok, errors, commit, key = verify_repository(repo, "/tmp/repo")

        self.assertFalse(ok)
        self.assertIn("cannot run gpg", " ".join(errors))
        self.assertFalse(any("no signing key was found" in e for e in errors))
        self.assertEqual(commit, "")
        self.assertEqual(key, "")

    def test_a_given_commit_is_checked_instead_of_the_checked_out_one(self) -> None:
        signers = {"checked-out": "PINNED", "fetched": "OTHER"}
        repo = {"verified": {"commit": "checked-out", "gpg_keys": ["PINNED"]}}
        with (
            patch(
                "pkgmgr.core.repository.verify.get_head_commit",
                return_value="checked-out",
            ),
            patch(
                "pkgmgr.core.repository.verify.get_latest_signing_key",
                side_effect=lambda cwd, commit, pinned: signers[commit],
            ),
        ):
            here = verify_repository(repo, "/tmp/repo")
            ok, errors, commit, key = verify_repository(
                repo, "/tmp/repo", commit="fetched"
            )

        self.assertEqual(here, (True, [], "checked-out", "PINNED"))
        self.assertEqual((ok, commit, key), (False, "fetched", "OTHER"))
        self.assertEqual(len(errors), 2)

    def test_pins_that_check_nothing_fail(self) -> None:
        cases = (
            ({"gpg_keys": None}, "pins neither"),
            ({"gpg_keys": []}, "pins neither"),
            ({"gpg_key": ["ABC"]}, "pins neither"),
            ({"commit": "", "gpg_keys": {}}, "pins neither"),
            ({"gpg_keys": 1234}, "list of key ids"),
            ({"commit": "head", "gpg_keys": [1234]}, "list of key ids"),
        )
        for pins, needle in cases:
            with (
                self.subTest(pins=str(pins)),
                patch(
                    "pkgmgr.core.repository.verify.get_head_commit",
                    return_value="head",
                ),
            ):
                ok, errors, _commit, _key = verify_repository(
                    {"verified": pins}, "/srv/repo"
                )

                self.assertFalse(ok)
                self.assertIn(needle, " ".join(errors))

    def test_not_repository_error_is_not_caught(self) -> None:
        repo = {"verified": {"commit": "expected", "gpg_keys": None}}
        with (
            patch(
                "pkgmgr.core.repository.verify.get_head_commit",
                side_effect=GitNotRepositoryError("no repo"),
            ),
            self.assertRaises(GitNotRepositoryError),
        ):
            verify_repository(repo, "/srv/no-repo")
