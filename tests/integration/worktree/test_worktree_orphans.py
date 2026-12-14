from __future__ import annotations

import io
import json
import os
import time
import unittest
from contextlib import redirect_stdout

from pkgmgr.actions.worktree import orphans
from tests.integration.worktree.test_worktree import WorktreeFixture
from tests.support.git_sandbox import git


class TestWorktreeOrphans(WorktreeFixture, unittest.TestCase):
    def _run(self, roots: list[str], cwds: dict[int, str]) -> tuple[int, dict]:
        out = io.StringIO()
        with self._host(cwds), redirect_stdout(out):
            code = orphans.worktree_orphans(
                roots,
                stale_days=0,
                top=5,
                as_json=True,
                include=[],
                exclude=[],
                merged_into=[],
                sizes=False,
            )
        return code, json.loads(out.getvalue())

    def _report(self, cwds: dict[int, str]) -> dict[str, dict]:
        code, printed = self._run([self.repo], cwds)
        self.assertEqual(code, 0)
        rows = printed["repos"][0]["rows"]
        return {row["branch"]: row for row in rows if row["branch"]}

    def test_refused_repository_exits_2_and_keeps_the_others(self) -> None:
        bare = os.path.join(self.root, "develop-only")
        os.makedirs(bare)
        git(bare, "init", "--quiet", "-b", "develop")
        git(bare, "commit", "--quiet", "--allow-empty", "-m", "work")
        git(bare, "checkout", "--quiet", "--detach")

        code, printed = self._run([self.repo, bare], {})

        branches = {row["branch"] for row in printed["repos"][0]["rows"]}
        self.assertEqual(code, 2)
        self.assertIn("merged", branches)

    def test_classes_and_proposals(self) -> None:
        git(self.repo, "checkout", "-b", "lonely", "main")
        self._commit("lonely")
        git(self.repo, "checkout", "main")
        time.sleep(1.1)
        rows = self._report({})

        self.assertEqual(rows["main"]["class"], "active")
        self.assertEqual(rows["merged"]["class"], "merged-clean")
        self.assertEqual(rows["merged"]["proposal"], "pkgmgr gc")
        self.assertEqual(rows["dirty"]["class"], "merged-dirty")
        self.assertEqual(rows["lonely"]["class"], "stale-open")
        self.assertEqual(rows["lonely"]["unpushed"], 1)
        self.assertEqual(rows["wip"]["class"], "active")

    def test_busy_worktree_is_kept(self) -> None:
        rows = self._report({4242: self.merged_wt})

        self.assertEqual(rows["merged"]["class"], "merged-clean")
        self.assertTrue(
            rows["merged"]["proposal"].startswith("keep (process: pid 4242")
        )


if __name__ == "__main__":
    unittest.main()
