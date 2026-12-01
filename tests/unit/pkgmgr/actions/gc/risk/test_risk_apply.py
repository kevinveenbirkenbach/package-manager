from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from pkgmgr.actions.gc.risk import git_items, plan, tmp_items
from tests.unit.pkgmgr.actions.gc.risk.risk_fixture import (
    BARE_CONTAINER,
    DANGLING_ID,
    OLD_CACHE,
    RiskPlanFixture,
)


class TestApplyLow(RiskPlanFixture, unittest.TestCase):
    def test_apply_deletes_exactly_the_low_items(self) -> None:
        repo_refs, origin_refs = self.refs(self.repo), self.refs(self.origin)
        tmp_before = set(os.listdir(self.tmp))
        _, low_plan, _ = self.run_gc(level="low")
        self.docker.calls.clear()
        self.commands.clear()

        code, printed, _ = self.run_gc(level="low", apply=True)

        self.assertEqual(code, 0)
        self.assertEqual(sorted(self.risks(printed)), sorted(self.risks(low_plan)))
        self.assertEqual({e["result"] for e in printed["items"]}, {"done"})
        self.assertFalse(os.path.exists(self.wt["done"]))
        for name in ("dirty", "stack", "pushed", "wip", "cherry"):
            self.assertTrue(os.path.isdir(self.wt[name]), name)
        self.assertEqual(self.refs(self.repo), repo_refs)
        self.assertEqual(self.refs(self.origin), origin_refs)
        self.assertEqual(
            tmp_before - set(os.listdir(self.tmp)), {"old-done.log", "old-stopped"}
        )
        self.assertEqual(
            self.docker.writes(),
            [
                ["image", "rm", DANGLING_ID],
                [
                    "builder",
                    "prune",
                    "--force",
                    "--filter",
                    f"id={OLD_CACHE}",
                    "--filter",
                    "until=168h",
                ],
                ["container", "rm", BARE_CONTAINER],
            ],
        )
        for argv in self.commands:
            self.assertFalse({"push", "-D", "update-ref"} & set(argv), argv)

    def test_branch_filter_applies_to_its_git_items_only(self) -> None:
        tmp_before = sorted(os.listdir(self.tmp))
        self.include = ["done"]

        code, printed, _ = self.run_gc(level="low", apply=True)

        self.assertEqual(code, 0)
        self.assertEqual(
            [(e["name"], e["result"]) for e in printed["items"]],
            [(self.wt["done"], "done")],
        )
        self.assertIn(plan.INCLUDE_ONLY_GIT, printed["warnings"])
        self.assertEqual(self.docker.calls, [])
        self.assertEqual(sorted(os.listdir(self.tmp)), tmp_before)
        for name in ("dirty", "stack", "pushed", "wip", "cherry"):
            self.assertTrue(os.path.isdir(self.wt[name]), name)

    def test_worktree_changed_after_plan_is_skipped(self) -> None:
        real_rebuild = git_items._rebuild

        def dirty_then_rebuild(repo, item):
            with open(os.path.join(self.wt["done"], "late.txt"), "w") as fh:
                fh.write("late")
            return real_rebuild(repo, item)

        with patch.object(git_items, "_rebuild", side_effect=dirty_then_rebuild):
            code, printed, _ = self.run_gc(level="low", apply=True)
        done = self.entry(printed, self.wt["done"])

        self.assertEqual(code, 0)
        self.assertTrue(done["result"].startswith("skipped: changed since plan"))
        self.assertTrue(os.path.isfile(os.path.join(self.wt["done"], "late.txt")))

    def test_negative_control_refusals_delete_nothing(self) -> None:
        repo_refs = self.refs(self.repo)
        tmp_before = sorted(os.listdir(self.tmp))
        for level, host_ns in (("medium", True), ("high", True), ("low", False)):
            with self.subTest(level=level, host_ns=host_ns):
                self.docker.calls.clear()
                self.host_ns = host_ns
                code, printed, err = self.run_gc(level=level, apply=True)

                self.assertEqual(code, 2)
                self.assertEqual(printed, {})
                self.assertIn("Refusing", err)
                self.assertEqual(self.docker.calls, [])
        self.assertTrue(os.path.isdir(self.wt["done"]))
        self.assertEqual(self.refs(self.repo), repo_refs)
        self.assertEqual(sorted(os.listdir(self.tmp)), tmp_before)

    def test_bad_owner_file_is_refused(self) -> None:
        with open(self.owners, "w") as fh:
            fh.write("[1, 2]")
        code, printed, err = self.run_gc(level="low", apply=True)

        self.assertEqual((code, printed), (2, {}))
        self.assertIn("owner file", err)
        self.assertTrue(os.path.isdir(self.wt["done"]))
        self.assertTrue(os.path.isfile(self.t["old-done.log"]))

    def _owners_after_plan(self, content: str | None) -> tuple[int, dict]:
        real_apply = plan._apply

        def rewrite_then_apply(*args):
            if content is None:
                os.unlink(self.owners)
            else:
                with open(self.owners, "w") as fh:
                    fh.write(content)
            return real_apply(*args)

        with patch.object(plan, "_apply", side_effect=rewrite_then_apply):
            code, printed, _ = self.run_gc(level="low", apply=True)
        return code, printed

    def test_owner_status_changed_after_plan_keeps_the_scratch(self) -> None:
        running = json.dumps({self.t["old-stopped"]: "running"})

        code, printed = self._owners_after_plan(running)
        stopped = self.entry(printed, self.t["old-stopped"])

        self.assertEqual(code, 0)
        self.assertEqual(
            stopped["result"], "skipped: changed since plan (owner task is running)"
        )
        self.assertTrue(os.path.isdir(self.t["old-stopped"]))

    def test_owner_file_gone_after_plan_fails_and_keeps_the_scratch(self) -> None:
        code, printed = self._owners_after_plan(None)

        self.assertEqual(code, 1)
        for name in ("old-stopped", "old-done.log"):
            self.assertTrue(
                self.entry(printed, self.t[name])["result"].startswith("failed:"), name
            )
            self.assertTrue(os.path.lexists(self.t[name]), name)

    def test_mount_below_scratch_is_never_low(self) -> None:
        real_walk = tmp_items.walk

        def mounted(path, *args):
            stats = real_walk(path, *args)
            if path == self.t["old-stopped"]:
                stats.mounts = 1
            return stats

        with patch.object(tmp_items, "walk", side_effect=mounted):
            code, printed, _ = self.run_gc(level="low", apply=True)

        self.assertEqual(code, 0)
        self.assertNotIn(self.t["old-stopped"], self.risks(printed))
        self.assertTrue(os.path.isdir(self.t["old-stopped"]))


if __name__ == "__main__":
    unittest.main()
