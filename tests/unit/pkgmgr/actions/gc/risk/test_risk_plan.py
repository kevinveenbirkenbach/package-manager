from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch.default_ref import NO_TREE_DEFAULT
from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.gc.risk import plan
from pkgmgr.cli.commands.worktree import handle_gc
from pkgmgr.cli.parser import create_parser
from tests.support.git_sandbox import git
from tests.unit.pkgmgr.actions.gc.risk.risk_fixture import (
    BARE_CONTAINER,
    BUSY_CACHE,
    DANGLING_ID,
    NEW_CACHE,
    OLD_CACHE,
    RUNNING_CONTAINER,
    TAGGED_ID,
    USED_ID,
    VOLUME_CONTAINER,
    RiskPlanFixture,
)


class TestRiskRules(RiskPlanFixture, unittest.TestCase):
    def test_git_rules(self) -> None:
        code, printed, _ = self.run_gc(level="high")
        risks = self.risks(printed)

        self.assertEqual(code, 0)
        expected = {
            self.wt["done"]: "low",
            self.wt["dirty"]: "high",
            self.wt["wip"]: "high",
            self.wt["pushed"]: "medium",
            self.wt["stack"]: "medium",
            self.wt["cherry"]: "medium",
            "old": "medium",
            "main": "high",
        }
        for name, risk in expected.items():
            with self.subTest(name=name):
                self.assertEqual(risks[name], risk)
        done = self.entry(printed, self.wt["done"])
        self.assertEqual(done["steps"], ["worktree"])
        self.assertEqual(done["pr"], "none")
        cherry = self.entry(printed, self.wt["cherry"])
        self.assertEqual(cherry["reason"], "head is on no remote")

    def test_local_proof_needs_no_forge(self) -> None:
        self.forge = ForgeFacts(unavailable="no GitHub token")
        _, printed, _ = self.run_gc(level="high")
        done = self.entry(printed, self.wt["done"])

        self.assertEqual(done["risk"], "low")
        self.assertEqual(done["pr"], "unknown")
        self.assertEqual(done["skip"], "forge unavailable")

    def test_a_forge_that_gave_no_answer_leaves_nothing_low(self) -> None:
        self.forge = ForgeFacts(unavailable="GitHub API failed", unanswered=True)
        _, printed, _ = self.run_gc(level="high")
        done = self.entry(printed, self.wt["done"])

        self.assertEqual((done["risk"], done["steps"]), ("medium", []))
        self.assertEqual(done["skip"], "forge did not answer")

    def test_forge_absence_never_hides_a_worktree_hold(self) -> None:
        self.forge = ForgeFacts(unavailable="no GitHub token")
        git(self.repo, "worktree", "lock", "--reason", "kept", self.wt["done"])
        _, printed, _ = self.run_gc(level="high")
        done = self.entry(printed, self.wt["done"])

        self.assertEqual((done["risk"], done["skip"]), ("medium", "lock: kept"))

    def test_open_pull_request_is_not_low(self) -> None:
        self.forge = ForgeFacts(open_heads={"done": 9})
        _, printed, _ = self.run_gc(level="high")
        done = self.entry(printed, self.wt["done"])

        self.assertEqual((done["risk"], done["pr"]), ("medium", "open #9"))

    def test_docker_rules(self) -> None:
        _, printed, _ = self.run_gc(level="high")
        risks = self.risks(printed)

        self.assertEqual(risks[DANGLING_ID], "low")
        self.assertEqual(risks[TAGGED_ID], "medium")
        self.assertEqual(risks[OLD_CACHE], "low")
        self.assertEqual(risks[NEW_CACHE], "medium")
        self.assertEqual(risks[BARE_CONTAINER], "low")
        self.assertEqual(risks[VOLUME_CONTAINER], "medium")
        self.assertEqual(risks["demo_data"], "medium")
        self.assertEqual(risks["live_data"], "high")
        for absent in (USED_ID, BUSY_CACHE, RUNNING_CONTAINER):
            self.assertNotIn(absent, risks)
        volume = self.entry(printed, "demo_data")
        self.assertEqual(
            (volume["compose_project"], volume["links"], volume["size_bytes"]),
            ("demo", 0, 2 * 10**9),
        )
        image = self.entry(printed, DANGLING_ID)
        self.assertEqual(image["size_bytes"], 1_500_000_000)

    def test_tmp_rules(self) -> None:
        _, printed, _ = self.run_gc(level="high")
        risks = self.risks(printed)

        self.assertEqual(risks[self.t["old-done.log"]], "low")
        self.assertEqual(risks[self.t["old-stopped"]], "low")
        self.assertEqual(risks[self.t["new-done.log"]], "medium")
        self.assertEqual(risks[self.t["old-unknown.log"]], "medium")
        self.assertEqual(risks[self.t["old-running.log"]], "high")
        self.assertEqual(risks[self.t["checkout"]], "high")
        self.assertNotIn(os.path.join(self.tmp, "link"), risks)

    def test_risk_low_plan_lists_only_low_items(self) -> None:
        _, printed, _ = self.run_gc(level="low")

        self.assertEqual(
            sorted(self.risks(printed)),
            sorted(
                [
                    self.wt["done"],
                    DANGLING_ID,
                    OLD_CACHE,
                    BARE_CONTAINER,
                    self.t["old-done.log"],
                    self.t["old-stopped"],
                ]
            ),
        )
        self.assertEqual(printed["totals"]["low"]["count"], 6)

    def test_repository_without_default_is_skipped_not_fatal(self) -> None:
        odd = os.path.join(self.root, "odd")
        git(self.root, "init", "-b", "develop", odd)
        self._commit(odd, "odd")
        git(odd, "checkout", "--detach")

        code, printed, _ = self.run_gc_on([odd, self.repo], "high", False)

        self.assertEqual(code, 0)
        self.assertIn(f"{odd}: {NO_TREE_DEFAULT}", printed["warnings"])
        self.assertFalse(any(e.get("repo") == odd for e in printed["items"]))
        self.assertEqual(self.entry(printed, self.wt["done"])["risk"], "low")


class TestRiskCli(unittest.TestCase):
    def _gc(self, *argv: str) -> tuple[int, object]:
        args = create_parser("test").parse_args(["gc", *argv])
        ctx = SimpleNamespace(config_merged={"worktree_hooks": {}, "repositories": []})
        with (
            patch("pkgmgr.cli.commands.worktree.scan_repo_roots", return_value=["/r"]),
            patch("pkgmgr.cli.commands.worktree.risk_cleanup", return_value=0) as run,
            patch("pkgmgr.cli.commands.worktree.run_cleanup") as legacy,
            redirect_stderr(io.StringIO()),
            self.assertRaises(SystemExit) as stop,
        ):
            handle_gc(args, ctx)
        legacy.assert_not_called()
        return stop.exception.code, run

    def test_cli_forwards_risk_flags(self) -> None:
        code, run = self._gc(
            "--risk",
            "low",
            "--apply",
            "--json",
            "--owners",
            "/o.json",
            "--merged-into",
            "origin/main",
            "--sizes",
        )

        self.assertEqual(code, 0)
        run.assert_called_once_with(
            ["/r"],
            plan.RiskRequest(
                level="low",
                apply=True,
                as_json=True,
                owners_file="/o.json",
                include=[],
                exclude=[],
                merged_into=["origin/main"],
                sizes=True,
                min_age=None,
                hooks={},
                tmp_root=tempfile.gettempdir(),
                picks=(),
            ),
        )

    def test_cli_refuses_risk_with_report(self) -> None:
        code, run = self._gc("--risk", "low", "--report")

        self.assertEqual(code, 2)
        run.assert_not_called()

    def test_cli_refuses_a_pick_without_risk(self) -> None:
        code, run = self._gc("--pick", "ignored:/r/build")

        self.assertEqual(code, 2)
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
