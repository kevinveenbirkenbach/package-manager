from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.actions import proxy
from pkgmgr.core.command.run import start_command


class TestStatusOverManyRepositories(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repos = [self._repo(name) for name in "abcd"]

    def _repo(self, name: str, exists: bool = True) -> dict[str, str]:
        if exists:
            os.makedirs(os.path.join(self._tmp.name, "p", "o", name))
        return {"provider": "p", "account": "o", "repository": name}

    def _exec(
        self,
        prefix: str = "git",
        command: str = "status",
        extra_args: tuple[str, ...] = (),
        preview: bool = False,
    ) -> None:
        proxy.exec_proxy_command(
            prefix,
            self.repos,
            self._tmp.name,
            self.repos,
            command,
            list(extra_args),
            preview,
        )

    def _events(self, **call) -> list[str]:
        events = []

        def start(_command, cwd):
            events.append(f"start {os.path.basename(cwd)}")
            return object()

        def run(_command, cwd, preview, process):
            state = "started" if process else "own"
            events.append(f"print {os.path.basename(cwd)} {state}")

        with (
            patch.object(proxy, "start_command", side_effect=start),
            patch.object(proxy, "run_command", side_effect=run),
            patch.object(proxy, "MAX_AHEAD", 3),
        ):
            self._exec(**call)
        return events

    def test_each_status_starts_once_and_ahead_of_its_turn_to_print(self) -> None:
        expected = [
            *("start a", "start b", "start c", "print a started"),
            *("start d", "print b started"),
            *("print c started", "print d started"),
        ]
        self.assertEqual(self._events(), expected)
        self.assertEqual(self._events(extra_args=("-s", "--branch")), expected)

    def test_everything_but_a_plain_status_runs_one_after_the_other(self) -> None:
        serial = [f"print {name} own" for name in "abcd"]
        for call in (
            {"command": "commit"},
            {"prefix": "docker", "command": "status"},
            {"extra_args": ("-s", ";", "git", "pull")},
            {"preview": True},
        ):
            with self.subTest(call=call):
                self.assertEqual(self._events(**call), serial)

    def _output(self) -> tuple[str, str, int]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                self._exec()
            except SystemExit as exc:
                return out.getvalue(), err.getvalue(), exc.code
        return out.getvalue(), err.getvalue(), 0

    def test_the_output_is_the_one_of_a_serial_run(self) -> None:
        self.repos.insert(1, self._repo("absent", exists=False))
        self.repos.append({"provider": "p", "account": "o"})

        def fake(_command, cwd):
            name = os.path.basename(cwd)
            wait = "sleep 0.05; " if name == "a" else ""
            code = 3 if name == "b" else 0
            return start_command(
                f"{wait}echo out {name}; echo err {name} >&2; exit {code}", cwd
            )

        with (
            patch.object(proxy, "start_command", side_effect=fake),
            patch("pkgmgr.core.command.run.start_command", side_effect=fake),
        ):
            with patch.object(proxy, "_start", return_value=None):
                serial = self._output()
            ahead = self._output()

        self.assertEqual(ahead, serial)
        self.assertEqual(ahead[2], 3)
        self.assertIn("absent' not found", ahead[0])
        self.assertIn("Key 'repository' is missing.", ahead[0])


if __name__ == "__main__":
    unittest.main()
