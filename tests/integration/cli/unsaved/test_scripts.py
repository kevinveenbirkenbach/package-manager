from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout

import pkgmgr.cli
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser
from tests.integration.cli.unsaved._case import UnsavedCase
from tests.integration.repository.test_repository_delete import write
from tests.support.cli import run_cli


class TestWhatAScriptGets(UnsavedCase):
    def test_the_exit_code_tells_unsaved_from_unreadable(self) -> None:
        self._pushed("clean")
        write(self._pushed("work"), "notes.txt")
        write(self._configured("folder"), "notes.txt")
        self._configured("away")
        for argv, expected in (
            (("clean",), 0),
            (("--string", "clean"), 0),
            (("work", "clean"), 3),
            (("--string", "work"), 3),
            (("folder",), 1),
            (("work", "folder"), 1),
            ((), 1),
            (("--string", "away"), 0),
            (("away",), 1),
            (("work", "away"), 1),
            (("--string", "nothing"), 1),
            (("nobody",), 2),
        ):
            for form in ((), ("--json",), ("--list",)):
                with self.subTest(argv=argv, form=form):
                    code, out, err = run_cli(["unsaved", *form, *argv], self.ctx)
                    self.assertEqual(code, expected)
                    if "nothing" in argv or "nobody" in argv:
                        self.assertEqual(out, "")
                        self.assertNotEqual(err, "")
                    elif "--json" in form:
                        json.loads(out)
        self.assertIn("pkgmgr clone away", run_cli(["unsaved", "away"], self.ctx)[2])

    def test_a_config_that_cannot_be_read_exits_1(self) -> None:
        config = os.path.join(os.environ["HOME"], ".config", "pkgmgr")
        write(config, "config.yaml", "repositories: [")
        source = os.path.dirname(os.path.dirname(os.path.dirname(pkgmgr.cli.__file__)))
        for form in ((), ("--json",)):
            with self.subTest(form=form):
                done = subprocess.run(
                    [sys.executable, "-m", "pkgmgr", "unsaved", *form],
                    env={**os.environ, "PYTHONPATH": source},
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual((done.returncode, done.stdout), (1, ""))
                self.assertIn("[ERROR] config:", done.stderr)

    def test_a_named_repository_that_is_absent_does_not_steer_the_terminal(
        self,
    ) -> None:
        place = os.path.join(self.root, "away\x1b]0;owned\x07")
        self._configured("away", directory=place)
        code, _, err = run_cli(["unsaved", "away"], self.ctx)
        self.assertEqual(code, 1)
        self.assertIn("away\\x1b]0;owned\\x07", err)
        self.assertTrue(err.replace("\n", "").isprintable())

    def test_a_directory_that_no_file_can_have_counts_as_absent(self) -> None:
        write(self._pushed("work"), "notes.txt")
        self._configured("odd", directory=os.path.join(self.root, "a\0b"))
        self.assertEqual(self._states(), {"work": "unsaved", "odd": "absent"})

    def test_an_output_that_does_not_know_a_letter(self) -> None:
        write(self._pushed("demo"), "\u0142.txt")
        raw = io.BytesIO()
        ascii_only = io.TextIOWrapper(raw, encoding="ascii", write_through=True)
        with redirect_stdout(ascii_only), self.assertRaises(SystemExit) as stop:
            dispatch_command(create_parser("pkgmgr").parse_args(["unsaved"]), self.ctx)
        self.assertEqual(stop.exception.code, 3)
        self.assertIn(b"demo  \\u0142.txt is new\n", raw.getvalue())

    def test_the_json_holds_every_name(self) -> None:
        path = self._pushed("demo")
        names = [f"new-{number:02}.txt" for number in range(12)]
        for name in names:
            write(path, name)
        losses = self._json()["demo"]["places"][0]["losses"]
        self.assertEqual(losses, [{"kind": "files", "names": names}])
        shown = f"demo  {', '.join(names[:5])} and 7 more are new"
        self.assertEqual(self._unsaved()[1][0], shown)

    def test_two_repositories_of_one_name_have_a_full_name_each(self) -> None:
        write(self._pushed("demo"), "notes.txt")
        self.repos.append(
            {"provider": "github.com", "account": "you", "repository": "demo"}
        )
        self.assertEqual(self._unsaved()[1][0], "github.com/me/demo  notes.txt is new")


if __name__ == "__main__":
    unittest.main()
