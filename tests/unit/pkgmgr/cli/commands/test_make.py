from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli.commands import make as make_cmd
from pkgmgr.cli.parser import create_parser

REPOSITORY = {"provider": "github.com", "account": "alice", "repository": "demo"}


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(
        repositories_base_dir="/base",
        all_repositories=[REPOSITORY],
        user_config_path="/base/config.yaml",
    )


class MakeTests(unittest.TestCase):
    def _run(self, argv: list[str], selected: list[dict]):
        args = create_parser("").parse_args(argv)
        err = io.StringIO()
        with (
            patch.object(make_cmd, "exec_proxy_command") as proxy,
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            make_cmd.handle_make(args, _ctx(), selected)
        return raised.exception.code, proxy, err.getvalue()

    def test_a_dry_run_flag_behind_the_subcommand_previews(self):
        for argv in (
            ["make", "install", "--preview"],
            ["make", "deinstall", "--preview", "demo"],
        ):
            with self.subTest(argv=argv):
                code, proxy, _err = self._run(argv, [REPOSITORY])

                self.assertEqual(code, 0)
                self.assertIs(proxy.call_args.args[-1], True)

    def test_without_the_flag_make_runs_for_real(self):
        code, proxy, _err = self._run(["make", "install"], [REPOSITORY])

        self.assertEqual(code, 0)
        self.assertIs(proxy.call_args.args[-1], False)

    def test_an_empty_selection_runs_nothing_and_fails(self):
        code, proxy, err = self._run(["make", "install"], [])

        self.assertEqual(code, 1)
        proxy.assert_not_called()
        self.assertTrue(err.strip())


if __name__ == "__main__":
    unittest.main()
