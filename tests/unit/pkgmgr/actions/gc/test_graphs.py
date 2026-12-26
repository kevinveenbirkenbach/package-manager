from __future__ import annotations

import os
import sqlite3
import stat
import unittest
from unittest.mock import patch

from pkgmgr.actions.gc import graphs as graphs_module
from pkgmgr.actions.gc.graphs import drop_graphs, graphs
from pkgmgr.actions.gc.risk.graph_items import delete_graph, graph_items
from tests.support.code_graph import write_graph
from tests.support.git_sandbox import git, isolated_root
from tests.support.programs import needs_normal_user


def touch(path: str, data: bytes = b"") -> str:
    with open(path, "wb") as fh:
        fh.write(data)
    return path


class TestGraphs(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = isolated_root(self, {})
        self.cache = os.environ["CBM_CACHE_DIR"]

    def test_missing_cache_lists_nothing(self) -> None:
        self.assertEqual(graphs(), [])
        self.assertEqual(graph_items(), ([], []))

    def test_unreadable_db_is_reported_and_never_dropped(self) -> None:
        os.makedirs(self.cache)
        broken = touch(os.path.join(self.cache, "broken.db"), b"not sqlite" * 100)

        items, warnings = graph_items()

        self.assertEqual([(i["name"], i["risk"]) for i in items], [(broken, "medium")])
        self.assertEqual(warnings, [])
        self.assertEqual(drop_graphs(os.path.join(self.tmp, "gone")), [])
        self.assertTrue(os.path.exists(broken))

    def test_delete_skips_a_graph_whose_root_came_back(self) -> None:
        root = os.path.join(self.tmp, "back")
        db = write_graph(self.cache, "back", root)
        (entry,), _ = graph_items()
        git(self.tmp, "init", "-q", root)

        self.assertTrue(delete_graph(entry).startswith("skipped"))
        self.assertTrue(os.path.exists(db))

    def test_drop_removes_the_removed_roots_db_and_sidecars_only(self) -> None:
        gone = os.path.join(self.tmp, "gone")
        db = write_graph(self.cache, "gone", gone)
        touch(db + "-wal")
        touch(db + "-shm")
        write_graph(self.cache, "other", os.path.join(self.tmp, "other"))

        notes = drop_graphs(gone)

        self.assertEqual(len(notes), 1)
        self.assertEqual(os.listdir(self.cache), ["other.db"])

    def test_live_root_and_service_files_are_kept(self) -> None:
        live = os.path.join(self.tmp, "live")
        os.makedirs(live)
        db = write_graph(self.cache, "live", live)
        touch(os.path.join(self.cache, "_config.db"), b"x")
        touch(os.path.join(self.cache, "activity.db"), b"x")
        touch(os.path.join(self.cache, ".hook-a.db"), b"x")

        self.assertEqual(drop_graphs(live), [])
        self.assertEqual([g.path for g in graphs()], [db])
        self.assertTrue(os.path.exists(db))

    def test_reading_a_checkpointed_wal_db_creates_no_sidecars(self) -> None:
        db = write_graph(self.cache, "wal", os.path.join(self.tmp, "wal"))
        con = sqlite3.connect(db)
        con.execute("PRAGMA journal_mode=wal")
        con.close()

        self.assertEqual([g.root for g in graphs()], [os.path.join(self.tmp, "wal")])
        self.assertEqual(os.listdir(self.cache), ["wal.db"])

    def test_drop_keeps_a_graph_whose_root_came_back_during_the_scan(self) -> None:
        gone = os.path.join(self.tmp, "gone")
        db = write_graph(self.cache, "gone", gone)
        scan = graphs_module.graphs

        def scan_then_recreate():
            found = scan()
            os.makedirs(gone)
            return found

        with patch.object(graphs_module, "graphs", side_effect=scan_then_recreate):
            notes = drop_graphs(gone)

        self.assertEqual(len(notes), 1)
        self.assertIn("kept", notes[0])
        self.assertTrue(os.path.exists(db))

    def test_inherited_git_location_does_not_hide_a_live_root(self) -> None:
        live = os.path.join(self.tmp, "live")
        git(self.tmp, "init", "-q", live)
        write_graph(self.cache, "live", live)

        with patch.dict(os.environ, {"GIT_COMMON_DIR": self.tmp}):
            self.assertEqual(graph_items(), ([], []))

    @needs_normal_user
    def test_unreadable_git_metadata_is_medium_and_kept(self) -> None:
        locked = os.path.join(self.tmp, "locked")
        git(self.tmp, "init", "-q", locked)
        db = write_graph(self.cache, "locked", locked)
        meta = os.path.join(locked, ".git")
        os.chmod(meta, 0)
        self.addCleanup(os.chmod, meta, stat.S_IRWXU)

        (entry,), _ = graph_items()

        self.assertEqual(entry["risk"], "medium")
        self.assertTrue(delete_graph({**entry, "risk": "low"}).startswith("skipped"))
        self.assertTrue(os.path.exists(db))


if __name__ == "__main__":
    unittest.main()
