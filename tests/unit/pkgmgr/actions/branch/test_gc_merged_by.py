from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.branch.sweep import classify, probes, scan
from pkgmgr.actions.branch.sweep.model import FORGE_UNAVAILABLE
from pkgmgr.core.git.errors import GitRunError
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git

SHA = "a" * 40


MERGED = {SHA: {"main": 7}}


def _repo(merged_heads: dict[str, dict[str, int]]) -> SimpleNamespace:
    return SimpleNamespace(
        first_parent=set(),
        default="origin/main",
        bases={"main", "release"},
        repo="/repo",
        forge=SimpleNamespace(merged_heads=merged_heads),
    )


class TestMergedByOrder(unittest.TestCase):
    def _merged_by(self, *, line, patch_merged, merged_heads):
        with (
            patch.object(classify, "_is_ancestor", return_value=False),
            patch.object(classify, "_in_line", return_value=line),
            patch.object(classify, "_patch_merged", return_value=patch_merged),
        ):
            return classify._merged_by(_repo(merged_heads), SHA)

    def test_line_wins_over_forge(self):
        self.assertEqual(
            self._merged_by(line="release", patch_merged=False, merged_heads=MERGED),
            "line:release",
        )

    def test_patch_wins_over_forge(self):
        self.assertEqual(
            self._merged_by(line=None, patch_merged=True, merged_heads=MERGED),
            "patch",
        )

    def test_forge_only_when_git_has_no_evidence(self):
        self.assertEqual(
            self._merged_by(line=None, patch_merged=False, merged_heads=MERGED),
            "pr#7",
        )

    def test_a_pull_request_into_another_feature_branch_is_no_evidence(self):
        cases = {
            "pr#9": {"stack-1": 5, "release": 9},
            None: {"stack-1": 5},
        }
        for verdict, merged in cases.items():
            with self.subTest(merged=merged):
                self.assertEqual(
                    self._merged_by(
                        line=None, patch_merged=False, merged_heads={SHA: merged}
                    ),
                    verdict,
                )

    def test_unmerged_without_any_evidence(self):
        self.assertIsNone(
            self._merged_by(line=None, patch_merged=False, merged_heads={})
        )


class TestFailedMergeCheck(GcFixture, unittest.TestCase):
    def test_failed_merge_check_keeps_the_branch_and_scans_on(self) -> None:
        real_git = classify._git

        def timing_out(args: list[str], cwd: str) -> str:
            if args[0] == "cherry" and self.squashed_sha in args:
                raise GitRunError("git cherry timed out after 60 s")
            return real_git(args, cwd)

        with patch.object(classify, "_git", side_effect=timing_out):
            items = self._items(self._plan(host_ns=True, cwds={}))

        squashed = items["squashed"]
        self.assertEqual(squashed.state, "unmerged")
        self.assertFalse(squashed.merged)
        self.assertTrue(squashed.skip.startswith("merge check failed: "))
        self.assertFalse(squashed.eligible)
        self.assertEqual(items["merged"].state, "merged-clean")

    def test_failed_local_ancestry_check_keeps_the_branch_and_scans_on(self) -> None:
        git(self.repo, "branch", "local-only", "merged")
        git(self.repo, "branch", "local-other", "merged")
        real_ancestor_action = classify._ancestor_action

        def action_check_times_out(repo: classify.Repo, item: classify.Item) -> list:
            if item.branch != "local-only":
                return real_ancestor_action(repo, item)
            with patch.object(
                classify,
                "_is_ancestor",
                side_effect=GitRunError("git merge-base timed out after 60 s"),
            ):
                return real_ancestor_action(repo, item)

        with patch.object(
            classify, "_ancestor_action", side_effect=action_check_times_out
        ):
            items = self._items(self._plan(host_ns=True, cwds={}, scope="local"))

        failed = items["local-only"]
        self.assertEqual(failed.state, "unmerged")
        self.assertTrue(failed.skip.startswith("merge check failed: "))
        self.assertFalse(failed.eligible)
        self.assertEqual(items["local-other"].actions, ["local-branch"])

    def test_failed_merge_check_keeps_the_worktree_facts_read_before_it(self) -> None:
        baseline = self._items(self._plan(host_ns=True, cwds={}))["dirty"]
        real_merge_facts = scan._merge_facts

        def dirty_check_times_out(c, dirty: int, unread: str | None) -> dict:
            if c.item.branch == "dirty":
                raise classify.MergeCheckError("git cherry timed out after 60 s")
            return real_merge_facts(c, dirty, unread)

        with patch.object(scan, "_merge_facts", side_effect=dirty_check_times_out):
            failed = self._items(self._plan(host_ns=True, cwds={}))["dirty"]

        self.assertEqual(failed.state, "unmerged")
        self.assertTrue(failed.skip.startswith("merge check failed: "))
        self.assertGreater(failed.dirty, 0)
        for name in ("dirty", "worktree_state", "staged", "unstaged", "untracked"):
            self.assertEqual(getattr(failed, name), getattr(baseline, name), name)


class TestFailedFetch(GcFixture, unittest.TestCase):
    def test_failed_fetch_keeps_the_plan_but_skips_every_delete(self) -> None:
        git(self.repo, "remote", "set-url", "origin", os.path.join(self.root, "gone"))

        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]

        self.assertTrue(any(w.startswith("fetch failed: ") for w in plan.warnings))
        self.assertEqual(item.state, "merged-clean")
        self.assertTrue(item.actions)
        self.assertEqual(item.skip, scan.FETCH_FAILED)
        self.assertEqual([i for i in plan.items if i.eligible], [])

    def test_failed_fetch_overrides_the_forge_skip_risk_gc_accepts(self) -> None:
        git(self.repo, "remote", "set-url", "origin", os.path.join(self.root, "gone"))
        self.forge = ForgeFacts(unavailable="no GitHub token")

        items = self._items(self._plan(host_ns=True, cwds={}))

        self.assertEqual(items["merged"].skip, scan.FETCH_FAILED)
        self.assertEqual(
            [
                i.branch
                for i in items.values()
                if i.actions and i.skip == FORGE_UNAVAILABLE
            ],
            [],
        )

    def test_purge_after_a_failed_fetch_prompts_nothing_and_says_so(self) -> None:
        git(self.repo, "remote", "set-url", "origin", os.path.join(self.root, "gone"))
        err = io.StringIO()
        with (
            self._host({}),
            patch.object(probes, "_docker", return_value=""),
            patch("builtins.input", return_value="y") as prompt,
            redirect_stdout(io.StringIO()),
            redirect_stderr(err),
        ):
            gc.branch_purge(
                [self.repo],
                include=["dirty"],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )

        self.assertEqual(prompt.call_count, 0)
        self.assertIn("Deferring every delete in ", err.getvalue())
        self.assertTrue(os.path.isdir(self.dirty_wt))


if __name__ == "__main__":
    unittest.main()
