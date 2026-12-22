from __future__ import annotations

import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli.commands import mirror as mirror_cmd
from pkgmgr.cli.parser import create_parser

REPOSITORY = {"provider": "github.com", "account": "alice", "repository": "demo"}


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(
        repositories_base_dir="/base",
        all_repositories=[REPOSITORY],
        user_config_path="/base/config.yaml",
    )


class MirrorTests(unittest.TestCase):
    def _run(self, argv: list[str], selected: list[dict]):
        args = create_parser("").parse_args(argv)
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(mirror_cmd, "merge_mirrors") as merge,
            patch.object(mirror_cmd, "list_mirrors") as listed,
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            mirror_cmd.handle_mirror_command(_ctx(), args, selected)
        return raised.exception.code, (merge, listed), out.getvalue(), err.getvalue()

    def test_an_empty_selection_fails_on_stderr(self):
        code, (_merge, listed), out, err = self._run(["mirror", "list", "nope"], [])

        self.assertEqual(code, 1)
        listed.assert_not_called()
        self.assertEqual(out, "")
        self.assertIn("nope", err)

    def test_a_merge_onto_itself_is_a_usage_error_on_stderr(self):
        code, (merge, _listed), out, err = self._run(
            ["mirror", "merge", "file", "file", "demo"], [REPOSITORY]
        )

        self.assertEqual(code, 2)
        merge.assert_not_called()
        self.assertEqual(out, "")
        self.assertTrue(err.strip())


if __name__ == "__main__":
    unittest.main()
