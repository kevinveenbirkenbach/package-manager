from __future__ import annotations

import os
import unittest

from tests.support.cli import context_of, repositories_of, run_cli
from tests.support.git_sandbox import git, isolated_root


class FolderWithoutGitTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        for name in ("empty", "tagged"):
            os.makedirs(self._checkout(name))
        tagged = self._checkout("tagged")
        git(tagged, "init", "-q", "-b", "main")
        git(tagged, "commit", "-q", "--allow-empty", "-m", "init")
        git(tagged, "tag", "v1.0.0")

    def _checkout(self, name: str) -> str:
        return os.path.join(self.root, "github.com", "alice", name)

    def test_it_does_not_end_the_command_for_the_other_repositories(self) -> None:
        repositories = repositories_of("alice", "empty", "tagged")
        for argv in (
            ["version", "--all"],
            ["changelog", "--all"],
            ["version", "empty", "tagged"],
            ["changelog", "", "empty", "tagged"],
        ):
            with self.subTest(argv=" ".join(argv)):
                code, out, _ = run_cli(
                    argv, context_of(repositories, self.root, self.root)
                )

                self.assertEqual(code, 1, out)
                empty, tagged = out.split("Repository: ")[1:]
                self.assertIn("Could not read git tags", empty)
                self.assertIn("v1.0.0", tagged)


if __name__ == "__main__":
    unittest.main()
