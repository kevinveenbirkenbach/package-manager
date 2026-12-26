from __future__ import annotations

import os
import stat
import unittest
from unittest.mock import patch

from tests.support.code_graph import write_graph
from tests.support.programs import needs_normal_user
from tests.unit.pkgmgr.actions.gc.risk.risk_fixture import (
    RiskPlanFixture,
    start,
    write,
)


class TestRiskGraphs(RiskPlanFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.cache = os.environ["CBM_CACHE_DIR"]
        start(self, patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": self.root}))
        plain = os.path.join(self.root, "plain")
        os.makedirs(plain)
        gone = os.path.join(self.root, "gone")
        self.missing = write_graph(self.cache, "gone", gone)
        self.plain = write_graph(self.cache, "plain", plain)
        self.live = write_graph(self.cache, "live", self.repo)

    def graphs(self, printed: dict) -> dict[str, dict]:
        return {e["name"]: e for e in printed["items"] if e["kind"] == "graph"}

    def test_gc_lists_orphan_graphs(self) -> None:
        code, printed, _ = self.run_gc(level="low")

        graphs = self.graphs(printed)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(graphs), sorted([self.missing, self.plain]))
        self.assertEqual({e["risk"] for e in graphs.values()}, {"low"})

    def test_apply_removes_orphan_graphs_and_keeps_the_live_one(self) -> None:
        write(self.missing + "-wal", "")
        write(self.missing + "-shm", "")

        code, printed, _ = self.run_gc(level="low", apply=True)

        results = {e["result"] for e in self.graphs(printed).values()}
        self.assertEqual(code, 0)
        self.assertEqual(results, {"done"})
        self.assertEqual(os.listdir(self.cache), [os.path.basename(self.live)])

    @needs_normal_user
    def test_unreachable_root_is_medium_and_kept(self) -> None:
        locked = os.path.join(self.root, "locked")
        os.makedirs(os.path.join(locked, "repo"))
        hidden = write_graph(self.cache, "hidden", os.path.join(locked, "repo"))
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, stat.S_IRWXU)

        code, printed, _ = self.run_gc(level="medium", apply=False)
        verdict = self.graphs(printed)[hidden]
        self.run_gc(level="low", apply=True)

        self.assertEqual(code, 0)
        self.assertEqual(verdict["risk"], "medium")
        self.assertTrue(verdict["reason"].startswith("root not checkable: "))
        self.assertTrue(os.path.exists(hidden))


if __name__ == "__main__":
    unittest.main()
