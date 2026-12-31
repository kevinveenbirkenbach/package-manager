from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.configure import live
from pkgmgr.actions.repository.configure.live import (
    LiveError,
    Unreadable,
    gh_get,
    origin_slug,
    run_tool,
)
from tests.support.git_sandbox import git, isolated_root
from tests.unit.pkgmgr.core.git.ssh_alias import with_ssh_alias

from .fake_gh import Result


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

    def test_every_name_of_the_server_is_github_and_a_gist_is_no_repository(
        self,
    ) -> None:
        for number, (url, slug) in enumerate(
            (
                ("ssh://git@ssh.github.com:443/o/r.git", "o/r"),
                ("https://www.github.com/o/r.git", "o/r"),
                ("https://gist.github.com/o/0a1b2c.git", None),
            )
        ):
            with self.subTest(url=url):
                repo = Path(self._clone(f"name-{number}", url))
                if slug:
                    self.assertEqual(origin_slug(repo), slug)
                    continue
                with self.assertRaises(LiveError):
                    origin_slug(repo)

    def test_an_ssh_alias_for_github_is_github(self) -> None:
        with_ssh_alias(self)
        repo = Path(self._clone("alias", "git@github-work:o/r.git"))

        self.assertEqual(origin_slug(repo), "o/r")


class TestGhGet(unittest.TestCase):
    def test_a_used_up_rate_limit_is_no_missing_permission(self) -> None:
        cases = (
            ("gh: Resource not accessible by integration (HTTP 403)", True),
            ("gh: API rate limit exceeded for user ID 1. (HTTP 403)", False),
            ("gh: You have exceeded a secondary rate limit. (HTTP 403)", False),
            ("gh: API rate limit exceeded for user ID 1. (HTTP 429)", False),
        )
        for stderr, unreadable in cases:
            refused = Result([], 1, "", stderr)
            with self.subTest(stderr), patch("subprocess.run", return_value=refused):
                with self.assertRaises(LiveError) as caught:
                    gh_get("repos/o/r")
                self.assertEqual(isinstance(caught.exception, Unreadable), unreadable)


PRINT_TTY = (sys.executable, "-c", "import os; print(os.environ.get('GPG_TTY'))")


class TestRunTool(unittest.TestCase):
    def _tty(self, environ: dict[str, str], terminal: bool) -> str:
        with (
            patch.dict(os.environ, environ, clear=True),
            patch.object(live.os, "isatty", return_value=terminal),
            patch.object(live.os, "ttyname", return_value="/dev/pts/9"),
        ):
            return run_tool(list(PRINT_TTY)).stdout.strip()

    def test_gpg_tty_names_the_terminal_only_when_unset(self) -> None:
        path = {"PATH": os.environ["PATH"]}
        self.assertEqual(self._tty(path, True), "/dev/pts/9")
        self.assertEqual(
            self._tty({**path, "GPG_TTY": "/dev/pts/1"}, True), "/dev/pts/1"
        )
        self.assertEqual(self._tty(path, False), "None")


if __name__ == "__main__":
    unittest.main()
