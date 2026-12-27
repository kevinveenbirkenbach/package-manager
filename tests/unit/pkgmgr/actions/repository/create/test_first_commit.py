from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

from pkgmgr.actions.repository.create import create_repo
from tests.support.git_sandbox import git, isolated_root

try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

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

    def test_the_author_is_the_user_and_not_the_current_folder(self) -> None:
        root = Path(isolated_root(self, {**AUTHOR, "GIT_SSH_COMMAND": "false"}))
        name = 'Sam "the \\ tool" Doe\tÄ\x7f'
        git(str(root), "config", "--global", "user.name", name)
        git(str(root), "config", "--global", "user.email", 'sam"@example.invalid')
        other = root / "other"
        git(str(root), "init", "-q", str(other))
        git(str(other), "config", "user.name", 'X" }]\nscripts = { x = "y:z" }\n#')
        os.chdir(other)
        config = {"directories": {"repositories": str(root)}, "repositories": []}

        create_repo(
            "github.com/sam/tool",
            config,
            str(root / "config.yaml"),
            str(root / "bin"),
            remote=False,
            preview=False,
        )

        project = root / "github.com" / "sam" / "tool" / "pyproject.toml"
        read = tomllib.loads(project.read_text(encoding="utf-8"))["project"]
        self.assertEqual(
            read["authors"], [{"name": name, "email": 'sam"@example.invalid'}]
        )
        self.assertNotIn("scripts", read)


if __name__ == "__main__":
    unittest.main()
