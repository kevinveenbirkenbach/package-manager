from __future__ import annotations

import io
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import pkgmgr.core.command.run as run_mod
from tests.support.time_limit import time_limit


class TestRunCommand(unittest.TestCase):
    def test_preview_returns_success_without_running(self) -> None:
        with patch.object(run_mod.subprocess, "Popen") as popen_mock:
            result = run_mod.run_command(["echo", "hi"], cwd="/tmp", preview=True)
            self.assertEqual(result.returncode, 0)
            popen_mock.assert_not_called()

    def test_the_shown_command_does_not_steer_the_terminal(self) -> None:
        for preview in (True, False):
            out = io.StringIO()
            with redirect_stdout(out):
                run_mod.run_command(["true", "./a\x1b[2J.spec"], preview=preview)

            self.assertIn("a\\x1b[2J.spec", out.getvalue())
            self.assertNotIn("\x1b", out.getvalue())

    def test_success_streams_and_returns_completed_process(self) -> None:
        cmd = [
            "python3",
            "-c",
            "print('out'); import sys; print('err', file=sys.stderr)",
        ]

        with patch.object(run_mod.sys, "exit") as exit_mock:
            result = run_mod.run_command(cmd, allow_failure=False)

        self.assertEqual(result.returncode, 0)
        self.assertIn("out", result.stdout)
        self.assertIn("err", result.stderr)
        exit_mock.assert_not_called()

    def test_failure_exits_when_not_allowed(self) -> None:
        cmd = [
            "python3",
            "-c",
            "import sys; print('oops', file=sys.stderr); sys.exit(2)",
        ]

        with self.assertRaises(SystemExit) as ctx:
            run_mod.run_command(cmd, allow_failure=False)

        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("oops", ctx.exception.output)

    def test_failure_does_not_exit_when_allowed(self) -> None:
        cmd = [
            "python3",
            "-c",
            "import sys; print('oops', file=sys.stderr); sys.exit(3)",
        ]

        with patch.object(run_mod.sys, "exit") as exit_mock:
            result = run_mod.run_command(cmd, allow_failure=True)

        self.assertEqual(result.returncode, 3)
        self.assertIn("oops", result.stderr)
        exit_mock.assert_not_called()

    def test_a_missing_program_fails_or_is_returned_when_allowed(self) -> None:
        cmd = ["/nonexistent/program", "build"]

        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            run_mod.run_command(cmd)
        result = run_mod.run_command(cmd, allow_failure=True)

        self.assertEqual((raised.exception.code, result.returncode), (127, 127))
        self.assertIn("/nonexistent/program", result.stderr)

    def test_a_program_killed_by_a_signal_exits_like_in_a_shell(self) -> None:
        cmd = ["sh", "-c", "kill -9 $$"]

        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
            run_mod.run_command(cmd)

        self.assertEqual(raised.exception.code, 137)
        self.assertEqual(run_mod.run_command(cmd, allow_failure=True).returncode, 137)


class RunCommandOutputTests(unittest.TestCase):
    def _run(self, script: str, out: io.StringIO | None = None):
        err = io.StringIO()
        with (
            redirect_stdout(out or io.StringIO()),
            redirect_stderr(err),
            time_limit(10),
        ):
            result = run_mod.run_command([sys.executable, "-c", script])
        return result, err.getvalue()

    def test_an_unfinished_line_does_not_block_a_flood_on_the_other_pipe(self) -> None:
        result, err = self._run(
            "import sys\n"
            "sys.stdout.write('Compiling... ')\n"
            "sys.stdout.flush()\n"
            "sys.stderr.write('w' * 300_000)\n"
            "print('done')\n"
        )

        self.assertEqual(result.stdout, "Compiling... done\n")
        self.assertEqual((result.stderr, err), ("w" * 300_000, "w" * 300_000))

    def test_a_question_is_shown_while_the_program_waits_for_the_answer(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        answered = Path(scratch.name, "answered")

        class Terminal(io.StringIO):
            def write(self, text: str) -> int:
                written = super().write(text)
                if self.getvalue().endswith("Proceed? [Y/n] "):
                    answered.touch()
                return written

        result, _ = self._run(
            "import pathlib, time\n"
            "print('Proceed? [Y/n] ', end='', flush=True)\n"
            f"answered = pathlib.Path({str(answered)!r})\n"
            "deadline = time.monotonic() + 15\n"
            "while not answered.exists() and time.monotonic() < deadline:\n"
            "    time.sleep(0.01)\n"
            "print('yes')\n",
            Terminal(),
        )

        self.assertEqual(result.stdout, "Proceed? [Y/n] yes\n")

    def test_a_character_split_between_two_writes_stays_whole(self) -> None:
        terminal = io.StringIO()

        result, _ = self._run(
            "import os, time\n"
            "os.write(1, b'\\xf0\\x9f')\n"
            "time.sleep(0.3)\n"
            "os.write(1, b'\\x93\\xa6')\n",
            terminal,
        )

        self.assertEqual(result.stdout, "\N{PACKAGE}")
        self.assertIn("\N{PACKAGE}", terminal.getvalue())

    def test_bytes_that_are_no_text_are_replaced(self) -> None:
        result, _ = self._run("import os\nos.write(1, b'a\\xffb\\xf0')\n")

        self.assertEqual(result.stdout, "a\ufffdb\ufffd")


if __name__ == "__main__":
    unittest.main()
