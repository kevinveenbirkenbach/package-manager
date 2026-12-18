from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.configure.live import LiveError, origin_slug
from tests.support.git_sandbox import git, isolated_root


class TestOriginSlug(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})

    def _clone(self, name: str, url: str) -> str:
        path = os.path.join(self.root, name)
        git(self.root, "init", "-b", "main", path)
        git(path, "remote", "add", "origin", url)
        return path

    def test_inherited_git_dir_does_not_pick_the_repository(self) -> None:
        repo = self._clone("repo", "https://github.com/o/r.git")
        other = self._clone("other", "https://github.com/x/y.git")
        with patch.dict(os.environ, {"GIT_DIR": os.path.join(other, ".git")}):
            self.assertEqual(origin_slug(Path(repo)), "o/r")

    def test_insteadof_rewrite_decides_the_repository(self) -> None:
        repo = self._clone("repo", "gh:o/r")
        git(repo, "config", "url.https://github.com/.insteadOf", "gh:")
        self.assertEqual(origin_slug(Path(repo)), "o/r")

    def test_inherited_config_insteadof_decides_the_repository(self) -> None:
        repo = self._clone("repo", "gh:o/r")
        inherited = {
            "GIT_CONFIG_COUNT": "1",
            "GIT_CONFIG_KEY_0": "url.https://github.com/.insteadOf",
            "GIT_CONFIG_VALUE_0": "gh:",
        }
        with patch.dict(os.environ, inherited):
            self.assertEqual(origin_slug(Path(repo)), "o/r")

    def test_origin_git_reads_as_a_local_path_is_rejected(self) -> None:
        for url in ("github.com/o/r.git", "./github.com/o/r"):
            with self.subTest(url=url):
                repo = self._clone(f"repo-{len(url)}", url)
                with self.assertRaises(LiveError):
                    origin_slug(Path(repo))

    def test_scp_like_origin_is_accepted(self) -> None:
        repo = self._clone("repo", "git@github.com:o/r.git")
        self.assertEqual(origin_slug(Path(repo)), "o/r")


if __name__ == "__main__":
    unittest.main()
