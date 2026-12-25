from __future__ import annotations

import subprocess
import unittest
from pathlib import Path

from pkgmgr.actions.repository.create import create_repo
from tests.support.git_sandbox import isolated_root

AUTHOR = {
    "GIT_AUTHOR_NAME": "Sam",
    "GIT_AUTHOR_EMAIL": "sam@example.invalid",
    "GIT_COMMITTER_NAME": "Sam",
    "GIT_COMMITTER_EMAIL": "sam@example.invalid",
}


class TestFirstCommit(unittest.TestCase):
    def test_the_first_commit_of_a_new_project_holds_every_file(self) -> None:
        root = Path(isolated_root(self, {**AUTHOR, "GIT_SSH_COMMAND": "false"}))
        config = {"directories": {"repositories": str(root)}, "repositories": []}

        create_repo(
            "github.com/sam/tool",
            config,
            str(root / "config.yaml"),
            str(root / "bin"),
            remote=False,
            preview=False,
        )

        project = root / "github.com" / "sam" / "tool"
        committed = subprocess.check_output(
            ["git", "ls-tree", "--name-only", "HEAD"], cwd=project, text=True
        )
        self.assertEqual(
            {*committed.split(), ".git"}, {path.name for path in project.iterdir()}
        )
        self.assertIn("MIRRORS", committed)


if __name__ == "__main__":
    unittest.main()
