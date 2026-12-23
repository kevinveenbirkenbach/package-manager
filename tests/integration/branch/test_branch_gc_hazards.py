from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep import probes
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git, plant_hook

MIRROR = "+refs/heads/*:refs/heads/*"


class TestPlanKeepsLocalRefs(GcFixture, unittest.TestCase):
    def _refs(self) -> str:
        return git(self.repo, "for-each-ref", "refs/heads", "refs/tags")

    def test_a_plan_deletes_no_branch_a_refspec_maps_to(self) -> None:
        git(self.repo, "branch", "never-pushed", "wip")
        git(self.repo, "checkout", "--detach")
        git(self.repo, "config", "--add", "remote.origin.fetch", MIRROR)
        before = self._refs()

        plan = self._plan(host_ns=True, cwds={})

        self.assertEqual(self._refs(), before)
        self.assertIn(
            "fetch and remote branch deletes skipped: the repository config sets "
            "remote.origin.fetch to refs/heads/*",
            plan.warnings,
        )
        self.assertEqual(self._items(plan)["squashed"].actions, ["local-branch"])

    def test_a_plan_deletes_no_tag_that_is_only_here(self) -> None:
        git(self.repo, "tag", "never-pushed", "wip")
        git(self.repo, "config", "fetch.pruneTags", "true")
        before = self._refs()

        self._plan(host_ns=True, cwds={})

        self.assertEqual(self._refs(), before)


class TestRemoteOnThisHost(GcFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.marker = os.path.join(self.root, "ran")
        self.backup = os.path.join(self.root, "backup.git")
        git(self.root, "clone", "--bare", self.origin, self.backup)
        git(self.repo, "remote", "add", "backup", self.backup)
        git(self.repo, "fetch", "backup")

    def _execute(self, plan: gc.Repo) -> gc.Item:
        item = self._items(plan)["merged"]
        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)
        return item

    def _on(self, repo: str) -> str:
        return git(repo, "branch", "--list", "merged")

    def test_a_remote_with_a_hook_keeps_its_branches(self) -> None:
        plant_hook(self.backup, "pre-receive", self.marker)

        plan = self._plan(host_ns=True, cwds={})
        item = self._execute(plan)

        self.assertEqual(item.result, "done")
        self.assertFalse(os.path.exists(self.marker))
        self.assertEqual((self._on(self.origin), self._on(self.backup)), ("", "merged"))
        self.assertTrue(
            any("backup" in w and "pre-receive" in w for w in plan.warnings),
            plan.warnings,
        )

    def test_a_remote_without_hooks_loses_its_merged_branch(self) -> None:
        item = self._execute(self._plan(host_ns=True, cwds={}))

        self.assertEqual(item.result, "done")
        self.assertEqual((self._on(self.origin), self._on(self.backup)), ("", ""))

    def test_a_hook_planted_after_the_plan_stops_the_item(self) -> None:
        plan = self._plan(host_ns=True, cwds={})
        plant_hook(self.backup, "pre-receive", self.marker)

        item = self._execute(plan)

        self.assertTrue(item.result.startswith("skipped: "), item.result)
        self.assertIn("pre-receive", item.result)
        self.assertFalse(os.path.exists(self.marker))
        self.assertTrue(os.path.isdir(self.merged_wt))
        self.assertEqual(self._on(self.backup), "merged")

    def test_a_worktree_plan_says_nothing_about_the_remote(self) -> None:
        plant_hook(self.backup, "pre-receive", self.marker)

        plan = self._plan(host_ns=True, cwds={}, scope="worktree")

        self.assertEqual(plan.warnings, [])


if __name__ == "__main__":
    unittest.main()
