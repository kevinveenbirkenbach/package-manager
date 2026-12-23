from __future__ import annotations

import os
import unittest
from pathlib import Path

from tests.support.cli import context_of, repositories_of, run_cli
from tests.support.git_sandbox import git, isolated_root

CLEAR_SCREEN = "\x1b[2J"


class ForeignWordsTests(unittest.TestCase):
    def test_words_of_a_repository_do_not_steer_the_terminal(self) -> None:
        root = isolated_root(self, {})
        repo = Path(root, "github.com", "alice", "proj")
        repo.mkdir(parents=True)
        project = '[project]\nname = "proj"\nversion = "1.0.0\\u001b[2J"\n'
        Path(repo, "pyproject.toml").write_text(project, encoding="utf-8")
        build = f"pkgver=1.0.0{CLEAR_SCREEN}\n"
        Path(repo, "PKGBUILD").write_text(build, encoding="utf-8")
        checkout = os.fspath(repo)
        git(checkout, "init", "-q", "-b", "main")
        git(checkout, "commit", "-q", "--allow-empty", "-m", f"Fix{CLEAR_SCREEN}")
        for argv, escaped in ((["version", "proj"], 2), (["changelog", "", "proj"], 1)):
            with self.subTest(command=argv[0]):
                code, out, err = run_cli(
                    argv, context_of(repositories_of("alice", "proj"), root, root)
                )

                self.assertEqual(code, 0, out + err)
                self.assertEqual(out.count("\\x1b[2J"), escaped, out)
                self.assertNotIn("\x1b", out + err)


if __name__ == "__main__":
    unittest.main()
