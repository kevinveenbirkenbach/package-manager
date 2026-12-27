from __future__ import annotations

import os
import shutil
import unittest
from itertools import product
from pathlib import Path

from tests.support.cli import context_of, run_cli
from tests.support.git_sandbox import AUTHOR, git, isolated_root, origin_and_repo
from tests.support.programs import needs_programs


class CurrentCheckoutTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, AUTHOR)
        _origin, main = origin_and_repo(self.root)
        self.main = Path(main)
        self.worktree = self.main / ".worktrees" / "feature"
        git(main, "worktree", "add", "-b", "feature", str(self.worktree))
        self.clone = self.main / ".worktrees" / "clone"
        git(main, "clone", main, str(self.clone))
        self._edit(self.main, "unfinished work")

    def _edit(self, checkout: Path, text: str) -> None:
        (checkout / "init.txt").write_text(text, encoding="utf-8")

    def _text(self, checkout: Path) -> str:
        return (checkout / "init.txt").read_text(encoding="utf-8")

    def _run(self, cwd: Path, *argv: str) -> tuple[int, str, str]:
        entry = {
            "provider": "github.com",
            "account": "me",
            "repository": "repo",
            "directory": str(self.main),
        }
        base = os.path.join(self.root, "base")
        os.chdir(cwd)
        return run_cli(list(argv), context_of([entry], base, self.root))

    def test_reset_never_leaves_the_checkout_it_was_started_in(self) -> None:
        for checkout in (self.worktree, self.clone):
            with self.subTest(checkout=checkout.name):
                self._edit(checkout, "to be reset")
                (checkout / "deep" / "er").mkdir(parents=True)

                code, _, _ = self._run(
                    checkout / "deep" / "er", "reset", "-a", "--hard"
                )

                self.assertEqual(code, 0)
                self.assertEqual(self._text(checkout), "init")
                self.assertEqual(self._text(self.main), "unfinished work")

    def test_commit_takes_the_work_of_its_own_checkout(self) -> None:
        before = git(str(self.main), "rev-parse", "main")
        self._edit(self.worktree, "finished work")

        code, _, _ = self._run(self.worktree, "commit", "-a", "-am", "done")

        self.assertEqual(code, 0)
        self.assertEqual(
            git(str(self.main), "log", "-1", "--format=%s", "feature"), "done"
        )
        self.assertEqual(git(str(self.main), "rev-parse", "main"), before)
        self.assertEqual(self._text(self.main), "unfinished work")

    @needs_programs("make")
    def test_make_and_shell_run_in_the_checkout_around_them(self) -> None:
        for checkout in (self.main, self.worktree):
            rule = "install:\n\ttouch made\n"
            (checkout / "Makefile").write_text(rule, encoding="utf-8")

        self.assertEqual(self._run(self.worktree, "make", "install")[0], 0)
        self.assertEqual(self._run(self.worktree, "shell", "-c", "touch ran")[0], 0)

        for name in ("made", "ran"):
            self.assertTrue((self.worktree / name).exists(), name)
            self.assertFalse((self.main / name).exists(), name)

    def test_shell_takes_several_words_as_typed_and_one_as_a_line(self) -> None:
        for words in (["touch", "my file", "$HOME"], ["touch one; touch two"]):
            self.assertEqual(self._run(self.worktree, "shell", "-c", *words)[0], 0)

        for name in ("my file", "$HOME", "one", "two"):
            self.assertTrue((self.worktree / name).exists(), name)

    def test_version_describes_the_checkout_around_it(self) -> None:
        self.assertIn(
            f"Repository: {self.worktree}\n", self._run(self.worktree, "version")[1]
        )

    def test_the_name_of_a_folder_never_controls_the_terminal(self) -> None:
        folder = Path(self.root, "evil\x1b[2J")
        folder.mkdir()
        for argv in (("push",), ("code",), ("archive", "note.md")):
            with self.subTest(argv=" ".join(argv)):
                code, _out, err = self._run(folder, *argv)

                self.assertEqual(code, 1)
                self.assertIn("evil", err)
                self.assertNotIn("\x1b", err)

    def test_the_name_of_a_checkout_never_controls_the_terminal(self) -> None:
        clone = self.clone.rename(self.clone.with_name("evil\x1b[2J"))

        listed = self._run(clone, "status", "--list")
        ran = self._run(clone, "status")
        (clone / ".git" / "config").write_text("[broken", encoding="utf-8")
        refused = self._run(clone, "status")

        self.assertEqual([listed[0], ran[0], refused[0]], [0, 0, 1])
        for told in (listed[1], ran[1], refused[2]):
            self.assertIn("evil\\x1b[2J", told)
            self.assertNotIn("\x1b", told)

    def test_a_checkout_git_cannot_open_never_acts_on_the_one_around_it(self):
        shutil.rmtree(self.main / ".git" / "worktrees" / "feature")
        (self.clone / ".git" / "config").write_text("[broken", encoding="utf-8")
        commands = (
            ("reset", "-a", "--hard"),
            ("commit", "-a", "-am", "done"),
            ("shell", "-c", "touch ran"),
            ("release", "patch", "--force"),
        )
        for checkout, argv in product((self.worktree, self.clone), commands):
            with self.subTest(checkout=checkout.name, argv=" ".join(argv)):
                (checkout / "deep").mkdir(exist_ok=True)

                code, out, err = self._run(checkout / "deep", *argv)

                self.assertEqual((code, out), (1, ""))
                self.assertIn(f"{checkout},", err)
        self.assertEqual(self._text(self.main), "unfinished work")
        self.assertFalse((self.main / "ran").exists())
        self.assertEqual(git(str(self.main), "log", "--format=%s", "main"), "init")

    def test_a_clone_git_passes_over_never_acts_on_the_one_around_it(self) -> None:
        (self.clone / ".git" / "HEAD").unlink()
        for argv in (("reset", "-a", "--hard"), ("push",)):
            with self.subTest(argv=" ".join(argv)):
                code, out, err = self._run(self.clone, *argv)

                self.assertEqual((code, out), (1, ""))
                self.assertIn(f"{self.clone},", err)
        self.assertEqual(self._text(self.main), "unfinished work")

    def test_the_configured_checkout_is_used_inside_it_and_by_name(self) -> None:
        self._edit(self.worktree, "kept")

        self.assertEqual(
            self._run(self.worktree, "reset", "repo", "-a", "--hard")[0], 0
        )
        self.assertEqual(self._text(self.main), "init")
        self._edit(self.main, "to be reset")
        self.assertEqual(self._run(self.main, "reset", "-a", "--hard")[0], 0)

        self.assertEqual(self._text(self.main), "init")
        self.assertEqual(self._text(self.worktree), "kept")


if __name__ == "__main__":
    unittest.main()
