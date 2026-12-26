from __future__ import annotations

import os
import subprocess
import unittest

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep import execute as gc_execute
from tests.integration.test_branch_gc import GcFixture
from tests.support.programs import needs_programs


@needs_programs("docker")
class TestBranchGcContainer(GcFixture, unittest.TestCase):
    def _in_container(self, script: str) -> None:
        volume = f"{self.root}:/w"
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                volume,
                gc.CLEANUP_IMAGE,
                "sh",
                "-c",
                script,
            ],
            check=True,
            capture_output=True,
        )

    def test_execute_removes_foreign_owned_worktree_via_container(self) -> None:
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as fh:
            fh.write("node_modules/\n")
        foreign = "/w/wt-merged/node_modules"
        self.addCleanup(self._in_container, f"rm -rf {foreign}")
        self._in_container(
            f"mkdir -p {foreign}/pkg && touch {foreign}/pkg/index.js"
            f" && chown -R 65534:65534 {foreign}"
        )
        self.assertTrue(gc_execute._foreign_owned(self.merged_wt))
        self._remove_merged()


if __name__ == "__main__":
    unittest.main()
