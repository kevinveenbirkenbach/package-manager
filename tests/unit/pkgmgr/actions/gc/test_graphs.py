from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from pkgmgr.actions.gc.graphs import drop_graphs, graphs
from pkgmgr.actions.gc.risk.graph_items import delete_graph, graph_items
from tests.support.code_graph import write_graph


def touch(path: str, data: bytes = b"") -> str:
    with open(path, "wb") as fh:
        fh.write(data)
    return path


class TestGraphs(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = os.path.realpath(scratch.name)
        self.cache = os.path.join(self.tmp, "cache")
        environ = patch.dict(os.environ, {"CBM_CACHE_DIR": self.cache})
        environ.start()
        self.addCleanup(environ.stop)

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
        subprocess.run(["git", "init", "-q", root], check=True)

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


if __name__ == "__main__":
    unittest.main()
