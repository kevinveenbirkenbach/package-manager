from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.branch.sweep import plan, probes
from pkgmgr.cli.context import CLIContext
from tests.integration.branch.test_branch_close_drop import BranchFixture
from tests.support.cli import run_cli
from tests.support.git_sandbox import git

COMMANDS = (
    ["branch", "cleanup", "--apply"],
    ["branch", "close", "feat", "-f"],
    ["branch", "drop", "feat", "-f"],
)


class TestTwoServers(BranchFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.second = os.path.join(self.root, "second.git")
        git(self.root, "clone", "--bare", self.origin, self.second)
        git(self.repo, "remote", "set-head", "origin", "main")
        for server in (self.origin, self.second):
            git(self.repo, "remote", "set-url", "--add", "--push", "origin", server)

    def _run(self, argv: list[str]) -> tuple[int, str]:
        settings = {"worktree_hooks": {}, "repositories": []}
        ctx = CLIContext(settings, self.root, [], self.root, "config.yaml")
        os.chdir(self.repo)
        with (
            patch.object(gc, "host_pid_namespace", return_value=True),
            patch.object(probes, "_process_cwds", return_value={}),
            patch.object(probes, "list_compose_containers", return_value=[]),
            patch.object(plan, "fetch_forge_facts", return_value=ForgeFacts()),
        ):
            code, out, err = run_cli(argv, ctx)
        return code, out + err

    def _merged(self, *servers: str) -> None:
        """
        Args:
            servers: the bare repositories that get `feat`, which is merged
                into the `main` of both.
        """
        git(self.second, "update-ref", "-d", "refs/heads/feat")
        git(self.repo, "checkout", "-B", "feat", "main")
        self._commit(self.repo, "feature.txt")
        for server in servers:
            git(self.repo, "push", server, "feat")
        git(self.repo, "checkout", "main")
        git(self.repo, "merge", "--no-ff", "-m", "merge feat", "feat")
        git(self.repo, "push", "origin", "main")
        git(self.repo, "fetch", "origin")

    def _has_feat(self, *repos: str) -> list[bool]:
        return ["feat" in self._branches(repo) for repo in repos]

    def test_a_server_that_never_had_the_branch_is_no_failure(self) -> None:
        for argv in COMMANDS:
            with self.subTest(command=argv[1]):
                self._merged(self.origin)

                code, said = self._run(argv)

                self.assertEqual((code, "failed" in said), (0, False), said)
                self.assertEqual(self._has_feat(self.repo, self.origin), [False] * 2)

    def test_a_server_that_refuses_is_a_failure_and_is_named(self) -> None:
        git(self.second, "config", "receive.denyDeletes", "true")
        for argv in COMMANDS:
            with self.subTest(command=argv[1]):
                self._merged(self.origin, self.second)

                code, said = self._run(argv)

                self.assertEqual(code, 1, said)
                self.assertIn(f"{self.second} still has it", said)
                self.assertIn("git push --delete ADDRESS feat", said)
                self.assertEqual(
                    self._has_feat(self.origin, self.second), [False, True]
                )

    def test_newer_commits_on_the_other_server_survive_and_are_named(self) -> None:
        for argv in COMMANDS:
            with self.subTest(command=argv[1]):
                self._merged(self.origin, self.second)
                late = self._late_commit()
                git(self.repo, "push", self.second, "feat")
                git(self.repo, "update-ref", "refs/heads/feat", f"{late}^")

                code, said = self._run(argv)

                self.assertEqual(code, 1, said)
                self.assertIn(f"{self.second} has other commits", said)
                self.assertEqual(git(self.second, "rev-parse", "feat"), late)

    def test_a_server_that_does_not_answer_is_a_failure(self) -> None:
        gone = os.path.join(self.root, "gone.git")
        git(self.repo, "remote", "set-url", "--add", "--push", "origin", gone)
        git(self.repo, "branch", "feat")
        git(self.repo, "push", self.origin, "feat")

        code, said = self._run(["branch", "drop", "feat", "-f"])

        self.assertEqual(code, 1, said)
        self.assertIn(f"{gone} cannot be checked", said)
        self.assertEqual(self._has_feat(self.repo, self.origin), [False, False])

    def test_an_address_is_printed_without_its_login_and_escapes(self) -> None:
        self._merged(self.origin)
        addresses = {
            "me:se#cret@127.0.0.1:1/\x1b]0;d.git": "***@127.0.0.1:1/\\x1b]0;d.git",
            "me:se/cret@127.0.0.1:1/d.git": "***@127.0.0.1:1/d.git",
            "127.0.0.1:1/d@v1.git": "127.0.0.1:1/d@v1.git",
            "git@127.0.0.1:1/d@v2.git": "git@127.0.0.1:1/d@v2.git",
        }
        for address in addresses:
            url = f"http://{address}"
            git(self.repo, "remote", "set-url", "--add", "--push", "origin", url)

        code, said = self._run(["branch", "drop", "feat", "-f"])

        self.assertEqual(code, 1, said)
        for shown in addresses.values():
            self.assertIn(f"http://{shown} cannot be checked", said)
        self.assertNotIn("cret@", said)

    def test_a_branch_name_is_printed_without_escapes(self) -> None:
        git(self.second, "config", "receive.denyDeletes", "true")
        odd, shown = "feat\x9b2J", "'feat\\x9b2J'"
        for command in ("close", "drop"):
            with self.subTest(command=command):
                git(self.repo, "branch", odd, "main")
                for server in (self.origin, self.second):
                    git(self.repo, "push", server, f"refs/heads/{odd}")

                with patch("builtins.input", return_value="y") as asked:
                    code, said = self._run(["branch", command, odd])

                question = asked.call_args.args[0]
                self.assertEqual(code, 1, said)
                self.assertIn(shown, question)
                self.assertIn(f"git push --delete ADDRESS {shown}", said)
                self.assertNotIn("\x9b", question + said)

    def test_a_mirror_never_answers_for_the_server_that_refuses(self) -> None:
        self._merged(self.origin, self.second)
        git(self.second, "config", "receive.denyDeletes", "true")
        mirror = os.path.join(self.root, "mirror.git")
        git(self.root, "init", "--bare", mirror)
        git(self.repo, "config", "--unset-all", "remote.origin.pushurl")
        git(self.repo, "remote", "set-url", "--add", "origin", self.second)
        git(self.repo, "config", f"url.{mirror}.insteadOf", self.second)
        git(self.repo, "config", f"url.{self.second}.pushInsteadOf", self.second)

        code, said = self._run(["branch", "drop", "feat", "-f"])

        self.assertEqual(code, 1, said)
        self.assertIn(f"{self.second} cannot be checked", said)
        self.assertEqual(self._has_feat(self.second), [True])

    def test_a_cleanup_runs_no_hook_of_the_repository(self) -> None:
        self._merged(self.origin, self.second)
        hook = os.path.join(self.repo, ".git", "hooks", "pre-push")
        os.makedirs(os.path.dirname(hook), exist_ok=True)
        with open(hook, "w", encoding="utf-8") as fh:
            fh.write("#!/bin/sh\nexit 1\n")
        os.chmod(hook, 0o700)

        code, said = self._run(["branch", "cleanup", "--apply"])

        self.assertEqual(code, 0, said)
        self.assertEqual(self._has_feat(self.origin, self.second), [False, False])


if __name__ == "__main__":
    unittest.main()
