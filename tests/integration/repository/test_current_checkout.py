from __future__ import annotations

import os
import unittest
from pathlib import Path

from pkgmgr.cli.context import CLIContext
from tests.support.cli import run_cli
from tests.support.git_sandbox import AUTHOR, git, isolated_root, origin_and_repo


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
        ctx = CLIContext(
            config_merged={"repositories": [entry]},
            repositories_base_dir=os.path.join(self.root, "base"),
            all_repositories=[entry],
            binaries_dir=os.path.join(self.root, "bin"),
            user_config_path=os.path.join(self.root, "config.yaml"),
        )
        os.chdir(cwd)
        return run_cli(list(argv), ctx)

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
