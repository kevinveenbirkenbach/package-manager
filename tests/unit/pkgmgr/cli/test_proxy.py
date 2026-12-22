from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli import proxy
from pkgmgr.cli.parser import create_parser
from pkgmgr.core.git.errors import GitNotRepositoryError

REPOSITORY = {"provider": "github.com", "account": "alice", "repository": "demo"}


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(
        repositories_base_dir="/base",
        all_repositories=[REPOSITORY],
    )


class ProxySelectionTests(unittest.TestCase):
    def _run(self, argv: list[str]):
        args = create_parser("").parse_args(argv)
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(proxy, "exec_proxy_command") as executed,
            patch.object(proxy, "pull_with_verification") as pulled,
            patch.object(proxy, "clone_repos") as cloned,
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            proxy.maybe_handle_proxy(args, _ctx())
        calls = (executed, pulled, cloned)
        return raised.exception.code, calls, out.getvalue(), err.getvalue()

    def test_an_identifier_that_matches_nothing_runs_nothing_and_fails(self):
        for command in ("status", "pull", "clone"):
            with self.subTest(command=command):
                code, calls, out, err = self._run([command, "nope"])

                self.assertEqual(code, 1)
                for call in calls:
                    call.assert_not_called()
                self.assertEqual(out, "")
                self.assertIn("nope", err)

    def test_outside_every_repository_the_error_is_on_stderr(self):
        with patch.object(proxy.os, "getcwd", return_value="/elsewhere"):
            code, calls, out, err = self._run(["status"])

        self.assertEqual(code, 1)
        for call in calls:
            call.assert_not_called()
        self.assertEqual(out, "")
        self.assertIn("/elsewhere", err)

    def test_a_matching_identifier_runs_the_tool(self):
        code, (executed, _pulled, _cloned), _out, _err = self._run(
            ["status", "demo", "--preview", "-a", "--short"]
        )

        self.assertEqual(code, 0)
        self.assertEqual(executed.call_args.args[0], "git")
        self.assertEqual(executed.call_args.args[1], [REPOSITORY])
        self.assertEqual(executed.call_args.args[4:], ("status", ["--short"], True))

    def test_push_outside_a_working_copy_fails_on_stderr(self):
        args = create_parser("").parse_args(["push"])
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(proxy, "run", side_effect=GitNotRepositoryError("no repo")),
            patch.object(proxy, "push_repo_dirs") as pushed,
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            proxy.maybe_handle_proxy(args, _ctx())

        self.assertEqual(raised.exception.code, 1)
        pushed.assert_not_called()
        self.assertEqual(out.getvalue(), "")
        self.assertTrue(err.getvalue().strip())


if __name__ == "__main__":
    unittest.main()
