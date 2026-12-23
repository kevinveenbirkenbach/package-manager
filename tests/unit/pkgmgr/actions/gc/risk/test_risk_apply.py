from __future__ import annotations

import json
import os
import shutil
import unittest
from unittest.mock import patch

from pkgmgr.actions.branch.sweep.holds import losses
from pkgmgr.actions.gc.risk import git_items, plan
from tests.support.git_sandbox import git
from tests.unit.pkgmgr.actions.gc.risk.risk_fixture import (
    BARE_CONTAINER,
    DANGLING_ID,
    OLD_CACHE,
    RiskPlanFixture,
    write,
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

    def _after_plan(self, change) -> tuple[int, dict]:
        real_apply = plan._apply

        def change_then_apply(*args):
            change()
            return real_apply(*args)

        with patch.object(plan, "_apply", side_effect=change_then_apply):
            code, printed, _ = self.run_gc(level="low", apply=True)
        return code, printed

    def test_owner_status_changed_after_plan_keeps_the_scratch(self) -> None:
        running = json.dumps({self.t["old-stopped"]: "running"})

        code, printed = self._after_plan(lambda: write(self.owners, running))
        stopped = self.entry(printed, self.t["old-stopped"])

        self.assertEqual(code, 0)
        self.assertEqual(
            stopped["result"], "skipped: changed since plan (owner task is running)"
        )
        self.assertTrue(os.path.isdir(self.t["old-stopped"]))

    def test_owner_file_gone_after_plan_fails_and_keeps_the_scratch(self) -> None:
        code, printed = self._after_plan(lambda: os.unlink(self.owners))

        self.assertEqual(code, 1)
        for name in ("old-stopped", "old-done.log"):
            self.assertTrue(
                self.entry(printed, self.t[name])["result"].startswith("failed:"), name
            )
            self.assertTrue(os.path.lexists(self.t[name]), name)

    def test_docker_items_no_longer_low_after_plan_are_kept(self) -> None:
        def nothing_low() -> None:
            df = json.loads(self.docker.df)
            for row in df["Containers"]:
                row["LocalVolumes"] = "1"
            for row in df["BuildCache"]:
                row["InUse"] = "true"
            self.docker.df = json.dumps(df)
            self.docker.calls.clear()

        code, printed = self._after_plan(nothing_low)
        changed = {
            e["name"]: e["result"]
            for e in printed["items"]
            if e["kind"] in ("build-cache", "container")
        }

        self.assertEqual(code, 0)
        self.assertEqual(
            changed,
            dict.fromkeys((OLD_CACHE, BARE_CONTAINER), "skipped: changed since plan"),
        )
        self.assertEqual(self.docker.writes(), [["image", "rm", DANGLING_ID]])

    def test_docker_unreadable_after_plan_fails_and_deletes_nothing(self) -> None:
        def docker_gone() -> None:
            self.docker.df = "not json"
            self.docker.calls.clear()

        code, printed = self._after_plan(docker_gone)
        results = [
            e["result"]
            for e in printed["items"]
            if e["kind"] in ("image", "build-cache", "container")
        ]

        self.assertEqual(code, 1)
        self.assertTrue(results)
        for result in results:
            self.assertTrue(result.startswith("failed: revalidation failed"), result)
        self.assertEqual(self.docker.writes(), [])

    def test_a_checkout_deep_in_finished_scratch_is_kept(self) -> None:
        clone = os.path.join(self.t["old-stopped"], "deep", "clone")
        for kind in ("--quiet", "--bare"):
            with self.subTest(kind=kind):
                git(self.tmp, "init", kind, clone)
                self._old(self.t["old-stopped"])

                code, _, _ = self.run_gc(level="low", apply=True)

                self.assertEqual(code, 0)
                self.assertTrue(os.path.isdir(clone))
                shutil.rmtree(clone)

    def test_non_utf8_mount_elsewhere_keeps_the_plan_working(self) -> None:
        table = os.path.join(self.root, "mountinfo")
        with open(table, "wb") as fh:
            fh.write(b"36 35 98:0 / /mnt/\xff rw - ext4 /dev/x rw\n")

        with patch.object(losses, "MOUNTINFO", table):
            code, printed, _ = self.run_gc(level="low")

        self.assertEqual(code, 0)
        self.assertEqual(self.risks(printed).get(self.t["old-stopped"]), "low")

    def test_mount_at_or_below_scratch_is_never_low(self) -> None:
        stopped = self.t["old-stopped"]
        table = os.path.join(self.root, "mountinfo")
        exits = {stopped: 0, os.path.join(stopped, "deep"): 0, None: 1}
        for point, expected in exits.items():
            with self.subTest(point=point):
                if point is None:
                    table_path = os.path.join(self.root, "absent")
                else:
                    escaped = point.replace(" ", "\\040")
                    write(table, f"36 35 98:0 / {escaped} rw - ext4 /dev/x rw\n")
                    table_path = table
                with patch.object(losses, "MOUNTINFO", table_path):
                    code, printed, _ = self.run_gc(level="low", apply=True)

                self.assertEqual(code, expected)
                self.assertNotIn(stopped, self.risks(printed))
                self.assertTrue(os.path.isdir(stopped))

    def test_a_worktree_nobody_could_check_fails_the_run_after_the_rest(self) -> None:
        self.containers = None

        code, _, _ = self.run_gc(level="low", apply=True)

        self.assertEqual(code, 1)
        self.assertTrue(os.path.isdir(self.wt["done"]))
        self.assertFalse(os.path.exists(self.t["old-stopped"]))


if __name__ == "__main__":
    unittest.main()
