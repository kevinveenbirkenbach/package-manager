from __future__ import annotations

import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

from pkgmgr import cli


class MainErrorTests(unittest.TestCase):
    def _main(self, argv: list[str], **patches) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            patch("sys.argv", ["pkgmgr", *argv]),
            patch.multiple(cli, **patches),
            redirect_stdout(out),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            cli.main()
        return raised.exception.code, out.getvalue(), err.getvalue()

    def _failing_with(self, error: BaseException) -> tuple[int, str, str]:
        return self._main(
            ["list"],
            load_config=lambda _path: {},
            dispatch_command=Mock(side_effect=error),
        )

    def test_a_refusal_is_a_message_on_stderr_with_exit_code_one(self):
        code, out, err = self._failing_with(RuntimeError("the branch is behind"))

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("the branch is behind", err)
        self.assertNotIn("Traceback", err)

    def test_a_failed_child_process_is_a_message_with_exit_code_one(self):
        code, _out, err = self._failing_with(
            subprocess.CalledProcessError(3, ["git", "fetch", "origin"])
        )

        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)

    def test_a_closed_input_at_a_question_is_a_message(self):
        code, _out, err = self._failing_with(EOFError())

        self.assertEqual(code, 1)
        self.assertTrue(err.strip())

    def test_an_interrupt_exits_with_130(self):
        code, _out, err = self._failing_with(KeyboardInterrupt())

        self.assertEqual(code, 130)
        self.assertNotIn("Traceback", err)

    def test_a_bug_still_raises(self):
        with (
            patch("sys.argv", ["pkgmgr", "list"]),
            patch.multiple(
                cli,
                load_config=lambda _path: {},
                dispatch_command=Mock(side_effect=KeyError("bug")),
            ),
            self.assertRaises(KeyError),
        ):
            cli.main()

    def test_a_missing_implementation_still_raises(self):
        for bug in (NotImplementedError(), RecursionError("too deep")):
            with (
                self.subTest(bug=type(bug).__name__),
                patch("sys.argv", ["pkgmgr", "list"]),
                patch.multiple(
                    cli,
                    load_config=lambda _path: {},
                    dispatch_command=Mock(side_effect=bug),
                ),
                self.assertRaises(type(bug)),
            ):
                cli.main()

    def test_a_config_with_the_wrong_shape_names_the_file_and_runs_nothing(self):
        for content in ("repositories:\n", "directories:\n", b"\xff\xfe: 1\n"):
            with self.subTest(content=content), tempfile.TemporaryDirectory() as tmp:
                path = os.path.join(tmp, "config.yaml")
                mode = "wb" if isinstance(content, bytes) else "w"
                with open(path, mode) as handle:
                    handle.write(content)
                dispatched = Mock()

                code, out, err = self._main(
                    ["list", "--all"],
                    USER_CONFIG_PATH=path,
                    dispatch_command=dispatched,
                )

                self.assertEqual(code, 1)
                self.assertEqual(out, "")
                self.assertIn(path, err)
                dispatched.assert_not_called()

    def test_a_config_that_is_not_yaml_names_the_file_and_runs_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "config.yaml")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("repositories: [\n  broken")
            dispatched = Mock()

            code, out, err = self._main(
                ["list", "--all"],
                USER_CONFIG_PATH=path,
                dispatch_command=dispatched,
            )

        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn(path, err)
        dispatched.assert_not_called()


if __name__ == "__main__":
    unittest.main()
