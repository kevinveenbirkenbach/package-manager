from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
import warnings
from pathlib import Path
from unittest.mock import patch

from tests.support.cli import context_of, run_cli
from tests.support.programs import needs_normal_user

ROOT = Path(__file__).resolve().parents[3]
PASSING = "def test_runs(self): pass"
SKIPPED = '@unittest.skip("no such disk")\n    def test_left_out(self): pass'
SKIPS_ITSELF = """class Off(unittest.TestCase):
    @classmethod
    def setUpClass(cls): raise unittest.SkipTest("off")
    def test_off(self): pass
"""
HEIR = """@needs_programs("no-such-tool")
class Base(unittest.TestCase): pass
class Heir(Base):
    def test_equipped(self): pass
"""
UNEQUIPPED = '@needs_programs("no-such-tool")\n    def test_equipped(self): pass'


class HonestRunTests(unittest.TestCase):
    def _suite(self, *tests: str, above: str = "") -> Path:
        """
        Args:
            tests: the methods of the only test class of a new suite.
            above: what stands above the class, such as a decorator.

        Returns:
            The folder of this suite.
        """
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        head = "import unittest\nfrom tests.support.programs import needs_programs\n"
        body = textwrap.indent("\n".join(tests), "    ").replace("        ", "    ")
        Path(scratch.name, "test_case.py").write_text(
            f"{head}{above}\nclass Case(unittest.TestCase):\n{body}\n",
            encoding="utf-8",
        )
        return Path(scratch.name)

    def _run(
        self, suite: Path, *options: str, must_run: str = ""
    ) -> subprocess.CompletedProcess:
        discover = ["discover", "-s", str(suite), *options]
        return subprocess.run(
            [sys.executable, "-m", "tests.run", *discover],
            cwd=ROOT,
            env={
                **os.environ,
                "PYTHONPATH": str(ROOT),
                "TESTS_MUST_RUN": must_run,
            },
            check=False,
            capture_output=True,
            text=True,
        )

    def test_a_skipped_test_is_named_with_its_reason(self) -> None:
        done = self._run(self._suite(PASSING, SKIPPED))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Skipped tests: 1\n", done.stderr)
        self.assertIn("test_case.Case.test_left_out: no such disk\n", done.stderr)

    def test_a_run_without_a_skip_says_so(self) -> None:
        done = self._run(self._suite(PASSING))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Skipped tests: 0\n", done.stderr)

    def test_a_run_in_which_no_test_ran_is_red(self) -> None:
        for tests, above in (
            ((SKIPPED,), ""),
            ((PASSING, SKIPPED), '@unittest.skip("whole class")'),
            (("pass",), ""),
        ):
            with self.subTest(tests=tests, above=above):
                done = self._run(self._suite(*tests, above=above))
                self.assertEqual(done.returncode, 1)

    def test_a_passed_test_counts_beside_a_class_that_skips_itself(self) -> None:
        done = self._run(self._suite(PASSING, above=SKIPS_ITSELF))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("Skipped tests: 1\n", done.stderr)

    def test_a_skip_is_red_where_every_test_must_run(self) -> None:
        done = self._run(self._suite(PASSING, SKIPPED), must_run="1")
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("test_case.Case.test_left_out: no such disk\n", done.stderr)
        self.assertEqual(self._run(self._suite(PASSING), must_run="1").returncode, 0)

    def test_a_missing_program_turns_the_run_red(self) -> None:
        for tests, above in (
            ((PASSING, UNEQUIPPED), ""),
            ((PASSING,), '@needs_programs("no-such-tool")'),
            ((PASSING,), HEIR),
        ):
            with self.subTest(above=above):
                done = self._run(self._suite(*tests, above=above))
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn("not installed: no-such-tool", done.stderr)

    def test_a_test_file_that_unittest_passes_over_turns_the_run_red(self) -> None:
        for name in ("no_package/test_new.py", "test_not-a-module.py"):
            with self.subTest(name=name):
                suite = self._suite(PASSING)
                new = suite / name
                new.parent.mkdir(exist_ok=True)
                new.touch()
                done = self._run(suite)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(f"did not run: {new}\n", done.stderr)

    @needs_normal_user
    def test_a_folder_that_the_user_cannot_read_turns_the_run_red(self) -> None:
        suite = self._suite(PASSING)
        closed = suite / "closed"
        closed.mkdir(mode=0o000)
        done = self._run(suite)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"did not run: {closed}\n", done.stderr)

    @needs_normal_user
    def test_a_file_that_holds_no_test_is_not_missed(self) -> None:
        suite = self._suite(PASSING)
        (suite / "test_case.md").touch()
        cache = suite / "data" / "__pycache__"
        cache.parent.mkdir()
        cache.mkdir(mode=0o000)
        done = self._run(suite, "-p", "test_ca*")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_a_warning_that_no_user_sees_is_not_output_of_a_command(self) -> None:
        def leaves_a_process(*_args: object) -> None:
            warnings.warn("subprocess 7 is still running", ResourceWarning, 2)

        with patch("tests.support.cli.dispatch_command", leaves_a_process):
            printed = run_cli(["list"], context_of([], "/base", "/home"))
        self.assertEqual(printed, (0, "", ""))


if __name__ == "__main__":
    unittest.main()
