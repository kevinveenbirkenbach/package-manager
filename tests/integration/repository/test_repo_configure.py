from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

import pkgmgr
from tests.support.gh_program import GhProgram
from tests.support.git_sandbox import git, isolated_root
from tests.support.programs import needs_programs
from tests.unit.pkgmgr.actions.repository.configure.fake_gh import GITHUB_ORIGIN

SECRET = "only-github-may-see-this"
SENT = [
    ("BOT_APP_CLIENT_ID", "updater", "client"),
    ("BOT_APP_PRIVATE_KEY", "updater", SECRET),
]
DECLARATION = """\
extends: [automerge-ci]
apps:
  - name: merge
environments:
  - name: updater
    secrets:
      - name: BOT_APP_CLIENT_ID
        source: stdin
      - name: BOT_APP_PRIVATE_KEY
        source: file
        path: {key}
"""


def _routes() -> dict[str, Any]:
    return {
        "repos/o/r": {"id": 7, "default_branch": "main", "allow_auto_merge": False},
        "repos/o/r/environments/updater": {"protection_rules": []},
        "repos/o/r/environments/updater/secrets": {"secrets": []},
        "user/installations": {"installations": [{"id": 5, "app_slug": "merge"}]},
        "user/installations/5/repositories": {"repositories": [{"id": 7}]},
    }


@needs_programs("git")
class RepoConfigureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(isolated_root(self, {}))
        self.repo = self.root / "repo"
        self.tools = self.root / "tools"
        self.keys = self.root / "keys"
        for folder in (self.repo / ".github", self.tools, self.keys):
            folder.mkdir(parents=True)
        os.symlink(shutil.which("git"), self.tools / "git")
        git(str(self.repo), "init", "-b", "main")
        git(str(self.repo), "remote", "add", "origin", GITHUB_ORIGIN)
        key = self.keys / "app.pem"
        key.write_text(f"{SECRET}\n", encoding="utf-8")
        self.github = GhProgram(self, self.tools, _routes(), SECRET)
        self._declare(DECLARATION.format(key=key))
        self._allow(self.keys)

    def _declare(self, text: str) -> None:
        path = self.repo / ".github" / "repository.yml"
        path.write_text(text, encoding="utf-8")

    def _allow(self, folder: Path) -> None:
        config = self.root / "home" / ".config" / "pkgmgr" / "config.yaml"
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(
            f"repo_configure:\n  secret_sources:\n    files: [{folder}]\n",
            encoding="utf-8",
        )

    def _configure(self, mode: str, code: int) -> str:
        """
        Args:
            mode: --check, --dry-run or --apply.
            code: the exit code the run has to end with.

        Returns:
            Everything pkgmgr printed.
        """
        done = subprocess.run(
            [sys.executable, "-m", "pkgmgr", "repo", "configure", "repo", mode],
            cwd=self.root,
            env={
                **os.environ,
                "PATH": str(self.tools),
                "PYTHONPATH": str(Path(pkgmgr.__file__).parents[1]),
            },
            input="client\n",
            capture_output=True,
            text=True,
            check=False,
        )
        printed = done.stdout + done.stderr
        self.assertEqual(done.returncode, code, printed)
        return printed

    def _assert_refused(self, mode: str, reason: str) -> None:
        self.assertIn(reason, self._configure(mode, 2))
        self.assertEqual((self.github.writes, self.github.secrets), ([], []))

    def test_one_apply_brings_github_to_the_declared_state(self) -> None:
        self._configure("--check", 1)
        self._configure("--dry-run", 0)
        self.assertEqual((self.github.writes, self.github.secrets), ([], []))

        printed = self._configure("--apply", 0)

        self.assertEqual(
            [write[:2] for write in self.github.writes],
            [
                ("PATCH", "repos/o/r"),
                ("PUT", "repos/o/r/branches/main/protection"),
            ],
        )
        self.assertEqual(self.github.secrets, SENT)
        self.assertEqual(self.github.exposed, [])
        self.assertNotIn(SECRET, printed)

        self._configure("--check", 0)
        self._configure("--apply", 0)
        self.assertEqual(len(self.github.writes), 2)
        self.assertEqual(self.github.secrets, SENT)

    def test_an_app_without_access_fails_the_apply_but_not_the_check(self) -> None:
        self.github.routes["user/installations/5/repositories"]["repositories"] = []
        self.assertIn("apps[merge]", self._configure("--apply", 1))
        self._configure("--check", 0)

    def test_a_declaration_with_an_unknown_key_is_refused(self) -> None:
        self._declare("wiki: false\n")
        self._assert_refused("--check", "wiki")

    def test_a_missing_gh_is_refused(self) -> None:
        self.github.path.unlink()
        self._assert_refused("--check", "gh cannot start")

    def test_an_origin_on_another_host_is_refused(self) -> None:
        foreign = "https://git.example.org/o/r.git"
        git(str(self.repo), "remote", "set-url", "origin", foreign)
        self._assert_refused("--apply", "origin is not a GitHub repository")

    def test_a_file_the_user_did_not_allow_is_refused(self) -> None:
        self._allow(self.root / "elsewhere")
        self._assert_refused("--apply", "BOT_APP_PRIVATE_KEY")


if __name__ == "__main__":
    unittest.main()
