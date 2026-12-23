from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch

import pkgmgr.cli
from pkgmgr.core.credentials.types import NoCredentialsError
from pkgmgr.core.git.errors import GitRunError


class MainTests(unittest.TestCase):
    def setUp(self) -> None:
        for target, value in (
            ("pkgmgr.cli.load_config", lambda _: {}),
            ("sys.argv", ["pkgmgr", "list"]),
        ):
            started = patch(target, value)
            started.start()
            self.addCleanup(started.stop)

    def _stopped_by(self, raised: BaseException) -> tuple[int, str]:
        err = io.StringIO()
        with (
            patch("pkgmgr.cli.dispatch_command", side_effect=raised),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as stopped,
        ):
            pkgmgr.cli.main()
        return stopped.exception.code, err.getvalue()

    def test_an_expected_failure_is_a_message_and_no_traceback(self) -> None:
        for raised in (
            EOFError("input is closed"),
            GitRunError("git failed"),
            NoCredentialsError("no token"),
            RuntimeError("no editor"),
        ):
            with self.subTest(raised=repr(raised)):
                self.assertEqual(
                    self._stopped_by(raised), (1, f"[ERROR] list: {raised}\n")
                )

    def test_an_empty_directories_setting_means_the_defaults(self) -> None:
        for directories in (None, {"repositories": None, "binaries": ""}):
            with (
                self.subTest(directories=repr(directories)),
                patch("pkgmgr.cli.load_config") as load,
                patch("pkgmgr.cli.dispatch_command") as dispatch,
            ):
                load.return_value = {"directories": directories}
                pkgmgr.cli.main()

                context = dispatch.call_args.args[1]
                self.assertEqual(
                    (context.repositories_base_dir, context.binaries_dir),
                    (
                        os.path.expanduser("~/Repositories"),
                        os.path.expanduser("~/.local/bin"),
                    ),
                )

    def test_an_interrupt_has_the_exit_code_of_the_signal(self) -> None:
        self.assertEqual(self._stopped_by(KeyboardInterrupt())[0], 130)

    def test_a_file_name_that_is_no_utf_8_does_not_end_the_command(self) -> None:
        raw = io.BytesIO()
        terminal = io.TextIOWrapper(raw, encoding="utf-8")

        with (
            patch("sys.stdout", terminal),
            patch(
                "pkgmgr.cli.dispatch_command",
                side_effect=lambda *_: print(os.fsdecode(b"key\xff.pem"), flush=True),
            ),
        ):
            pkgmgr.cli.main()

        self.assertEqual(raw.getvalue(), b"key\\udcff.pem\n")


if __name__ == "__main__":
    unittest.main()
