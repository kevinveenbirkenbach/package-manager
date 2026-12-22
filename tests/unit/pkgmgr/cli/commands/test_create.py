from __future__ import annotations

import errno
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli import dispatch
from pkgmgr.cli.commands import repos
from pkgmgr.cli.parser import create_parser


def _ctx() -> SimpleNamespace:
    return SimpleNamespace(
        config_merged={},
        user_config_path="/base/config.yaml",
        binaries_dir="/base/bin",
        repositories_base_dir="/base",
        all_repositories=[],
    )


class CreateTests(unittest.TestCase):
    def _create(self, argv: list[str], effect):
        args = create_parser("").parse_args(["create", *argv])
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with (
            patch.object(repos, "create_repo", side_effect=effect) as created,
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            try:
                dispatch.dispatch_command(args, _ctx())
            except SystemExit as exit_:
                code = exit_.code
        return code, created, out.getvalue(), err.getvalue()

    def test_an_identifier_in_the_wrong_form_fails_without_a_traceback(self):
        code, _created, _out, err = self._create(["foo"], ValueError("bad form"))

        self.assertEqual(code, 1)
        self.assertIn("foo", err)
        self.assertIn("bad form", err)

    def test_the_identifiers_after_a_refused_one_are_still_created(self):
        code, created, _out, _err = self._create(
            ["foo", "github.com/alice/demo"], [ValueError("bad form"), None]
        )

        self.assertEqual(code, 1)
        self.assertEqual(created.call_count, 2)

    def test_a_new_repository_is_not_looked_up_in_the_config(self):
        with patch.object(dispatch, "get_selected_repos") as selected:
            code, created, _out, err = self._create(["github.com/alice/demo"], None)

        self.assertEqual(code, 0)
        created.assert_called_once()
        selected.assert_not_called()
        self.assertEqual(err, "")

    def test_a_dry_run_that_misses_the_directory_ends_with_a_message(self):
        missing = os.path.join(tempfile.gettempdir(), "pkgmgr-test-never-created")
        code, _created, _out, err = self._create(
            ["github.com/alice/demo", "--preview"],
            FileNotFoundError(errno.ENOENT, "No such file or directory", missing),
        )

        self.assertEqual(code, 1)
        self.assertIn("github.com/alice/demo", err)

    def test_a_dry_run_does_not_hide_a_missing_program(self):
        args = create_parser("").parse_args(
            ["create", "github.com/alice/demo", "--preview"]
        )
        missing_program = FileNotFoundError(errno.ENOENT, "No such file", "git")
        with (
            patch.object(repos, "create_repo", side_effect=missing_program),
            self.assertRaises(FileNotFoundError),
        ):
            dispatch.dispatch_command(args, _ctx())

    def test_a_missing_file_in_a_real_run_is_not_hidden(self):
        args = create_parser("").parse_args(["create", "github.com/alice/demo"])
        with (
            patch.object(repos, "create_repo", side_effect=FileNotFoundError("x")),
            self.assertRaises(FileNotFoundError),
        ):
            dispatch.dispatch_command(args, _ctx())


if __name__ == "__main__":
    unittest.main()
