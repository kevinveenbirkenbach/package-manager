from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

FOLLOW = Path("scripts", "test", "virgin", "readme.sh")
ROOT = Path(__file__).resolve().parents[4]
README = Path(__file__).with_name("fakes") / "README.md"


class ReadmeBlockTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        shutil.copytree((ROOT / FOLLOW).parent, (self.root / FOLLOW).parent)
        shutil.copy2(README, self.root)

    def _follow(self, number: int, built: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            ["bash", str(self.root / FOLLOW), str(number), "kpmx", str(built)],
            env={**os.environ, "HOME": str(self.root), "TMPDIR": str(self.root)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            check=False,
            start_new_session=True,
        )

    def test_the_lines_run_with_the_built_file_and_in_a_new_shell(self) -> None:
        wheel = self.root / "the wheel"
        wheel.write_text("built\n", encoding="utf-8")

        result = self._follow(1, wheel)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            result.stdout.splitlines(),
            [
                f"$ cat '{wheel}'",
                "built",
                "$ echo 'greeting=hello' >> ~/.bashrc",
                "[readme] A new terminal opens.",
                '$ echo "${greeting} from a new terminal"',
                "hello from a new terminal",
            ],
        )

    def test_the_greeting_of_a_new_shell_is_no_output_of_the_lines(self) -> None:
        wheel = self.root / "the wheel"
        wheel.write_text("built\n", encoding="utf-8")
        (self.root / ".bashrc").write_text("echo 'Welcome back.'\n", encoding="utf-8")

        result = self._follow(1, wheel)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("Welcome back.", result.stdout)
        self.assertIn("Welcome back.", result.stderr)
        self.assertIn("hello from a new terminal", result.stdout)

    def test_a_change_of_the_folder_counts_for_the_next_line(self) -> None:
        folder = self.root / "clone"
        folder.mkdir()

        result = self._follow(2, folder)

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines()[-1], str(folder))

    def test_the_first_failure_ends_it_in_both_shells(self) -> None:
        for number in (3, 4):
            with self.subTest(number=number):
                result = self._follow(number, self.root)

                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertNotIn("unreached", result.stdout)

    def test_a_block_that_would_load_something_else_is_refused(self) -> None:
        result = self._follow(5, self.root)

        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("kpmx", result.stderr)


if __name__ == "__main__":
    unittest.main()
