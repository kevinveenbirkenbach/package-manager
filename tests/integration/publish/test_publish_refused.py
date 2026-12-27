from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.publish import workflow
from tests.integration.publish.upload_server import upload_server
from tests.support.cli import context_of, repositories_of, run_cli
from tests.support.git_sandbox import AUTHOR, isolated_root
from tests.support.mirrors import pypi_checkout

NAMES = ("one", "two", "three")


class PublishRefusedTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, AUTHOR)
        self.repos = repositories_of("acme", *NAMES, "absent")
        for name, repo in zip(NAMES, self.repos):
            pypi_checkout(Path(self.root, "github.com", "acme", name))
            repo["mirrors"] = {"pypi": f"https://pypi.org/project/{name}/"}
        self.refused = {"one"}
        self.taken = upload_server(self, self.refused)

    def _publish(self, *argv: str) -> tuple[int, str]:
        ctx = context_of(self.repos, self.root, self.root)
        code, _, err = run_cli(["publish", *argv], ctx)
        return code, err

    def test_the_printed_command_publishes_what_the_server_refused(self) -> None:
        self.repos[1]["alias"] = "one"

        code, err = self._publish("--all", "--non-interactive")

        self.assertEqual((code, self.taken), (1, ["two", "three"]), err)
        self.assertIn("1 of 4 were not published: one.", err)
        self.assertIn(f"go on in {os.getcwd()} with:", err)

        self.refused.clear()
        again = err.rpartition("  pkgmgr publish ")[2].split()
        code, err = self._publish(*again)

        self.assertEqual((code, self.taken), (0, ["two", "three", "one"]), err)

    def test_a_full_disk_does_not_stop_the_others(self) -> None:
        checkout = workflow.tagged_checkout

        def full(repo_dir: str, tag: str, target: str) -> None:
            if repo_dir.endswith("two"):
                raise OSError(28, "No space left on device")
            checkout(repo_dir, tag, target)

        with patch("pkgmgr.actions.publish.workflow.tagged_checkout", full):
            code, err = self._publish(*NAMES, "absent", "--non-interactive")

        self.assertEqual((code, self.taken), (1, ["three"]), err)
        again = [f"github.com/acme/{name}" for name in ("one", "two", "absent")]
        self.assertIn(f"  pkgmgr publish {' '.join(again)} --non-interactive", err)

    def test_one_repository_or_a_preview_needs_no_summary(self) -> None:
        for argv, code in (
            (("one", "--non-interactive"), 1),
            (("one", "absent", "--preview"), 1),
            (("--all", "--preview"), 0),
        ):
            with self.subTest(argv=argv):
                found, err = self._publish(*argv)

                self.assertEqual((found, self.taken), (code, []), err)
                self.assertNotIn("were not published", err)


if __name__ == "__main__":
    unittest.main()
