from __future__ import annotations

import os
import signal
import unittest
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

from pkgmgr.actions.repository import pull
from pkgmgr.actions.repository._parallel import run_on_repos
from tests.integration.update.passwords._passwords import ASKING_SSH, PasswordCase

REPOS = [("one", "/one"), ("two", "/two"), ("three", "/three")]


class InOrderTests(PasswordCase):
    def test_pull_asks_for_one_repository_after_the_other(self) -> None:
        shell = self._asks_in_order(lambda: self._run("pull"))

        self.assertEqual(shell.code, 1, shell.shown)
        self.assertIn("2 of 2 pull(s) failed", shell.shown)

    def test_a_pull_that_verifies_asks_in_order_too(self) -> None:
        for repo in self.repos:
            repo["verified"] = {"commit": "0" * 40}

        shell = self._asks_in_order(lambda: self._run("pull"))

        self.assertEqual(shell.code, 1, shell.shown)

    def test_push_asks_for_one_repository_after_the_other(self) -> None:
        programs = self.root / "programs"
        programs.mkdir()
        (programs / "ssh").symlink_to(ASKING_SSH)
        path = f"{programs}{os.pathsep}{os.environ['PATH']}"
        hosts = ["me@one.example", "me@two.example"]
        for name, host in zip(("one", "two"), hosts, strict=True):
            self._checkout(name, f"{host}:tool.git")

        with patch.dict(os.environ, PATH=path):
            shell = self._shell(lambda: self._run("push", "--no-sign"), in_front=True)

        expected = [[f"Password for '{host}'"] for host in hosts]
        self.assertEqual(self._answered(shell), expected, shell.shown)
        self.assertIn("2 of 2 push(s) failed", shell.shown)
        self.assertNotIn("key to", shell.shown)

    def test_a_fetch_that_breaks_off_pulls_nothing(self) -> None:
        for repo in self.repos:
            repo["verified"] = {"commit": "0" * 40}
        self._behind_servers("me@")

        def dies(*_: object) -> None:
            os.kill(os.getpid(), signal.SIGKILL)

        said = StringIO()
        with (
            patch.object(pull, "_fetch_and_verify", dies),
            redirect_stdout(said),
            self.assertRaises(SystemExit) as ended,
        ):
            self._run("pull")

        self.assertEqual(ended.exception.code, 1)
        self.assertEqual(said.getvalue().count("Run it again with --jobs 1."), 2)
        self.assertEqual([server.got for server in self.servers.values()], [[], []])


class ResultTests(unittest.TestCase):
    def _run_on(self, jobs: int) -> tuple[object, str]:
        """
        Returns:
            The exit code of a run in which `two` fails, and what it printed.
        """

        def work(folder: str) -> tuple[bool, str]:
            print(f"works in {folder}")
            return folder != "/two", "no\nway"

        said = StringIO()
        with redirect_stdout(said), self.assertRaises(SystemExit) as ended:
            run_on_repos(REPOS, work, jobs=jobs, op_name="pull")
        return ended.exception.code, said.getvalue()

    def test_each_result_stands_below_the_output_of_its_repository(self) -> None:
        code, said = self._run_on(3)

        self.assertEqual(code, 1)
        self.assertEqual(
            said.partition("\n")[2],
            "works in /one\n[OK]   one\n"
            "works in /two\n[FAIL] two\n       no\n       way\n"
            "works in /three\n[OK]   three\n"
            "\n[SUMMARY] 1 of 3 pull(s) failed:\n  - two\n",
        )

    def test_one_by_one_only_the_failure_is_told(self) -> None:
        expected = "works in /one\nworks in /two\nno\nway\nworks in /three\n"

        self.assertEqual(self._run_on(1), (1, expected))

    def test_one_that_breaks_off_fails_and_stops_no_other(self) -> None:
        def work(folder: str) -> tuple[bool, str]:
            if folder == "/two":
                os.kill(os.getpid(), signal.SIGKILL)
            return True, ""

        said = StringIO()
        with redirect_stdout(said), self.assertRaises(SystemExit) as ended:
            run_on_repos(REPOS, work, jobs=3, op_name="push")

        self.assertEqual(ended.exception.code, 1)
        self.assertIn("[OK]   three", said.getvalue())
        self.assertIn("[FAIL] two\n       push ended without a result", said.getvalue())


if __name__ == "__main__":
    unittest.main()
