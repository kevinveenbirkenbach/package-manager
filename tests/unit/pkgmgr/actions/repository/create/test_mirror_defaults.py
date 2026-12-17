from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pkgmgr.actions.repository.create.mirrors import MirrorBootstrapper


class TestMirrorDefaults(unittest.TestCase):
    def _write(self, repo: str) -> str:
        MirrorBootstrapper().write_defaults(
            repo_dir=repo,
            primary="git@github.com:acme/repo.git",
            name="repo",
            preview=False,
        )
        return Path(repo, "MIRRORS").read_text(encoding="utf-8")

    def test_a_resume_keeps_the_mirrors_the_user_edited(self) -> None:
        with tempfile.TemporaryDirectory() as repo:
            Path(repo, "MIRRORS").write_text("custom\n", encoding="utf-8")

            self.assertEqual(self._write(repo), "custom\n")

    def test_a_fresh_create_writes_the_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as repo:
            written = self._write(repo)

        self.assertIn("git@github.com:acme/repo.git", written)
        self.assertIn("https://pypi.org/project/repo/", written)


if __name__ == "__main__":
    unittest.main()
