import subprocess
import unittest
from unittest.mock import patch

from pkgmgr.core.git.errors import GitNotRepositoryError
from pkgmgr.core.git.queries.get_latest_signing_key import (
    GitLatestSigningKeyQueryError,
    get_latest_signing_key,
)


class TestGetLatestSigningKey(unittest.TestCase):
    @patch(
        "pkgmgr.core.git.queries.get_latest_signing_key.subprocess.run",
        return_value=subprocess.CompletedProcess(
            args=["git", "log", "-1", "--format=%G? %GK"],
            returncode=0,
            stdout="G ABCDEF1234567890\n",
            stderr="",
        ),
    )
    def test_strips_output(self, _mock_run) -> None:
        out = get_latest_signing_key(cwd="/tmp/repo")
        self.assertEqual(out, "ABCDEF1234567890")

    def test_a_signature_that_does_not_count_names_the_key_and_the_reason(self) -> None:
        for status, reason in (
            ("B", "does not match"),
            ("E", "gpg --import"),
            ("X", "expired"),
            ("Y", "gpg --recv-keys"),
            ("R", "revoked"),
        ):
            result = subprocess.CompletedProcess(
                args=[], returncode=0, stdout=f"{status} KEY123\n", stderr=""
            )
            with (
                self.subTest(status=status),
                patch(
                    "pkgmgr.core.git.queries.get_latest_signing_key.subprocess.run",
                    return_value=result,
                ),
                self.assertRaisesRegex(
                    GitLatestSigningKeyQueryError, f"KEY123.*{reason}"
                ),
            ):
                get_latest_signing_key(commit="c0ffee")

    @patch(
        "pkgmgr.core.git.queries.get_latest_signing_key.subprocess.run",
        return_value=subprocess.CompletedProcess(
            args=["git", "log", "-1", "--format=%G? %GK"],
            returncode=1,
            stdout="",
            stderr="boom",
        ),
    )
    def test_wraps_git_run_error(self, _mock_run) -> None:
        with self.assertRaisesRegex(GitLatestSigningKeyQueryError, "boom"):
            get_latest_signing_key(cwd="/tmp/repo")

    @patch(
        "pkgmgr.core.git.queries.get_latest_signing_key.subprocess.run",
        return_value=subprocess.CompletedProcess(
            args=["git", "log", "-1", "--format=%G? %GK"],
            returncode=128,
            stdout="",
            stderr="fatal: not a git repository",
        ),
    )
    def test_does_not_catch_not_repository_error(self, _mock_run) -> None:
        with self.assertRaises(GitNotRepositoryError):
            get_latest_signing_key(cwd="/tmp/no-repo")

    @patch(
        "pkgmgr.core.git.queries.get_latest_signing_key.subprocess.run",
        return_value=subprocess.CompletedProcess(
            args=["git", "log", "-1", "--format=%G? %GK"],
            returncode=0,
            stdout="N \n",
            stderr="error: cannot run gpg: No such file or directory",
        ),
    )
    def test_raises_when_git_reports_gpg_runtime_error(self, _mock_run) -> None:
        with self.assertRaisesRegex(GitLatestSigningKeyQueryError, "cannot run gpg"):
            get_latest_signing_key(cwd="/tmp/repo")
