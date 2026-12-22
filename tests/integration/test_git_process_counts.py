from __future__ import annotations

import io
import os
import subprocess
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.repository.pull import pull_with_verification
from tests.support.git_sandbox import git, isolated_root, origin_and_repo


class TestGitProcessesOfOnePull(unittest.TestCase):
    def setUp(self) -> None:
        self.base = isolated_root(self, {})
        account = os.path.join(self.base, "p", "a")
        os.makedirs(account)
        _origin, self.repo_dir = origin_and_repo(account)

    def _pull(self, verified: dict | None) -> tuple[list[str], str]:
        repo = {
            "provider": "p",
            "account": "a",
            "repository": "repo",
            "verified": verified,
        }
        with (
            patch("subprocess.run", wraps=subprocess.run) as run,
            patch("builtins.input", return_value="n"),
            redirect_stdout(io.StringIO()) as out,
        ):
            pull_with_verification([repo], self.base, [repo], [], False, False)
        return [call.args[0][1] for call in run.call_args_list], out.getvalue()

    def test_a_verified_repository_is_asked_each_question_once(self) -> None:
        head = git(self.repo_dir, "rev-parse", "HEAD")

        self.assertEqual(
            self._pull({"commit": head}), (["ls-remote", "log", "pull"], "")
        )

    def test_a_failed_verification_still_stops_before_the_pull(self) -> None:
        commands, out = self._pull({"commit": "0" * 40})

        self.assertEqual(commands, ["ls-remote", "log"])
        self.assertIn("Warning: Verification failed for repo:", out)

    def test_without_an_expectation_the_remote_is_asked_by_the_pull_only(self) -> None:
        self.assertEqual(self._pull(None), (["log", "pull"], ""))

    def test_a_path_that_is_no_directory_stops_before_any_pull(self) -> None:
        os.rename(self.repo_dir, f"{self.repo_dir}.moved")
        with open(self.repo_dir, "w", encoding="utf-8"):
            pass

        with (
            patch("subprocess.run", wraps=subprocess.run) as run,
            self.assertRaises(NotADirectoryError) as raised,
        ):
            self._pull(None)
        self.assertEqual(raised.exception.filename, self.repo_dir)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
