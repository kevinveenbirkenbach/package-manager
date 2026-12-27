from __future__ import annotations

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep import changes
from pkgmgr.actions.branch.sweep import execute as gc_execute
from pkgmgr.core.git.errors import GitBaseError
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git


class TestExecuteAfterThePlan(GcFixture, unittest.TestCase):
    def _execute_merged(self, after_removal) -> gc.Item:
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        remove = gc_execute._remove_worktree

        def remove_then(repo_root: str, path: str) -> list[str]:
            notes = remove(repo_root, path)
            after_removal()
            return notes

        with patch.object(gc_execute, "_remove_worktree", side_effect=remove_then):
            gc.execute(plan, item)
        return item

    def test_a_branch_moved_after_the_check_is_kept_and_the_item_fails(self) -> None:
        item = self._execute_merged(
            lambda: git(self.repo, "branch", "-f", "merged", "main")
        )
        self.assertTrue(item.result.startswith("failed"), item.result)
        self.assertEqual(
            git(self.repo, "rev-parse", "merged"), git(self.repo, "rev-parse", "main")
        )

    def test_a_branch_checked_out_again_after_the_check_is_kept(self) -> None:
        again = os.path.join(self.root, "wt-again")
        item = self._execute_merged(
            lambda: git(self.repo, "worktree", "add", again, "merged")
        )
        self.assertIn("checked out", item.result)
        self.assertTrue(os.path.isdir(again))
        git(self.repo, "rev-parse", "--verify", "refs/heads/merged")

    def test_a_branch_a_rebase_holds_after_the_check_is_kept(self) -> None:
        def hold() -> None:
            state = os.path.join(self.repo, ".git", "rebase-merge")
            os.makedirs(state)
            with open(os.path.join(state, "head-name"), "w", encoding="utf-8") as fh:
                fh.write("refs/heads/merged\n")

        item = self._execute_merged(hold)
        self.assertIn("rebase in progress", item.result)
        git(self.repo, "rev-parse", "--verify", "refs/heads/merged")

    def test_an_unreadable_hold_fails_the_item_without_raising(self) -> None:
        undecodable = UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte")
        with patch(
            "pkgmgr.actions.branch.tips._held_branches", side_effect=undecodable
        ):
            item = self._execute_merged(lambda: None)
        self.assertTrue(item.result.startswith("failed"), item.result)
        git(self.repo, "rev-parse", "--verify", "refs/heads/merged")

    def test_an_unchanged_branch_is_deleted(self) -> None:
        item = self._execute_merged(lambda: None)
        self.assertTrue(item.result.startswith("done"), item.result)
        self.assertNotIn("merged", git(self.repo, "branch", "--list", "merged"))

    def test_a_default_gone_before_apply_fails_the_item_without_raising(
        self,
    ) -> None:
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        with patch.object(
            gc_execute, "_rebuild", side_effect=GitBaseError("bad revision origin/main")
        ):
            gc.execute(plan, item)
        self.assertEqual(item.result, "failed: bad revision origin/main")
        self.assertTrue(os.path.isdir(self.merged_wt))

    def test_an_unreadable_config_fails_the_item_without_raising(self) -> None:
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        with patch.object(
            gc_execute, "push_hazards", side_effect=GitBaseError("bad config line 3")
        ):
            gc.execute(plan, item)
        self.assertEqual(item.result, "failed: bad config line 3")
        self.assertTrue(os.path.isdir(self.merged_wt))


class TestHoldsInThePlan(GcFixture, unittest.TestCase):
    def _apply_merged(self) -> dict:
        out = io.StringIO()
        with self._host({}), redirect_stdout(out), redirect_stderr(io.StringIO()):
            gc.cleanup(
                [self.repo],
                scope="all",
                apply=True,
                as_json=True,
                include=["merged"],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )
        items = json.loads(out.getvalue())["repos"][0]["items"]
        return next(item for item in items if item["branch"] == "merged")

    def test_a_branch_a_symbolic_ref_holds_is_skipped_before_teardown(self) -> None:
        git(self.repo, "symbolic-ref", "refs/heads/alias", "refs/heads/merged")

        item = self._apply_merged()

        self.assertEqual(item["skip"], "target of symbolic ref refs/heads/alias")
        self.assertEqual(item["actions"], [])
        self.assertIsNone(item["result"])
        self.assertTrue(os.path.isdir(self.merged_wt))
        git(self.repo, "rev-parse", "--verify", "refs/heads/merged")

    def test_a_branch_only_its_own_worktree_checks_out_is_removed(self) -> None:
        item = self._apply_merged()

        self.assertIsNone(item["skip"])
        self.assertIn("worktree", item["actions"])
        self.assertIn("local-branch", item["actions"])
        self.assertEqual(item["result"], "done")
        self.assertFalse(os.path.exists(self.merged_wt))
        self.assertEqual(git(self.repo, "branch", "--list", "merged"), "")


class TestWorktreeStatusRunsNoFilter(unittest.TestCase):
    def test_a_filter_configured_after_any_check_never_runs(self) -> None:
        with tempfile.TemporaryDirectory() as tree:
            git(tree, "init", "-q")
            with open(os.path.join(tree, "edited"), "w") as handle:
                handle.write("old")
            git(tree, "add", "edited")
            git(tree, "commit", "-q", "-m", "base")
            with open(os.path.join(tree, "staged"), "w") as handle:
                handle.write("s")
            git(tree, "add", "staged")
            marker = os.path.join(tree, "filter-ran")
            git(tree, "config", "filter.mark.clean", f"touch {marker}; cat")
            with open(os.path.join(tree, ".git", "info", "attributes"), "w") as handle:
                handle.write("* filter=mark\n")
            with open(os.path.join(tree, "edited"), "w") as handle:
                handle.write("new")
            with open(os.path.join(tree, "untracked"), "w") as handle:
                handle.write("u")

            status = changes.worktree_status(tree)

            self.assertFalse(os.path.exists(marker))
        self.assertEqual(status, (["edited", "staged", "untracked"], 1, 1, 1))


if __name__ == "__main__":
    unittest.main()
