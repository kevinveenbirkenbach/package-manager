from __future__ import annotations

import json
import subprocess
from pathlib import Path

from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    AGENT,
    OPERATOR,
    OWNER,
    GithubReadonlyCase,
)

PASSED_EXIT = 3


class GhPassthroughCase(GithubReadonlyCase):
    def setUp(self) -> None:
        super().setUp()
        self.store_token(AGENT, OWNER)
        self.state["passthrough_exit"] = PASSED_EXIT

    def run_gh(self, *args: str, cwd: Path | None = None, env: dict | None = None):
        base = {"GH_TOKEN": OPERATOR, "GIT_CEILING_DIRECTORIES": str(self.base.parent)}
        self.calls.unlink(missing_ok=True)
        return self.run_cli("gh", *args, env={**base, **(env or {})}, cwd=cwd)

    def git(self, clone: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(clone), *args], check=True)

    def clone_with(self, remote: str, url: str, name: str) -> Path:
        clone = self.base / name
        subprocess.run(["git", "init", "-q", str(clone)], check=True)
        self.git(clone, "remote", "add", remote, url)
        return clone

    def assert_ran_for_owner(self, done, gh_args: list[str]) -> None:
        self.assertEqual(done.returncode, PASSED_EXIT, done.stderr)
        self.assertEqual(json.loads(done.stdout), gh_args)
        [call] = self.gh_calls()
        self.assertEqual(call["config"], str(self.owner_dir))
        self.assertEqual(call["args"], gh_args)
        self.assertEqual(call["overrides"], [])
        self.assertTrue(call["keyring_blocked"])
        self.assert_no_secret(done, AGENT, OPERATOR)

    def assert_refused(self, done, needle: str) -> None:
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(needle, done.stderr)
        self.assertEqual(self.gh_calls(), [])
        self.assert_no_secret(done, AGENT, OPERATOR)


class SetupProofCase(GithubReadonlyCase):
    def setup_agent(self):
        return self.run_cli("setup", "--owner", OWNER, stdin=AGENT)

    def refused(self, needle: str) -> None:
        done = self.setup_agent()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(needle, done.stdout)
        self.assertFalse(self.store.exists())
        self.assertEqual(
            [c for c in self.gh_calls() if c["args"][:2] == ["auth", "login"]], []
        )
        self.assert_no_secret(done, AGENT)
