from __future__ import annotations

import json
import os
import threading
import unittest

from pkgmgr.core.lock import locked
from tests.unit.pkgmgr.cli.commands.test_workspace import WorkspaceFixture


class TestWorkspaceLock(WorkspaceFixture):
    def test_an_add_waits_for_the_lock_and_keeps_the_entry_added_meanwhile(
        self,
    ) -> None:
        other = self.repos / "other"
        other.mkdir()
        results: list[tuple[int, str, str]] = []
        with locked(str(self.workspace.resolve())):
            worker = threading.Thread(target=lambda: results.append(self.add()))
            worker.start()
            worker.join(0.5)
            self.assertTrue(worker.is_alive())
            data = json.loads(self.workspace.read_text(encoding="utf-8"))
            data["folders"].append({"path": "../Repositories/other"})
            self.workspace.write_text(json.dumps(data), encoding="utf-8")
        worker.join(10)
        self.assertEqual(results[0][0], 0, results[0][2])
        self.assertEqual(
            json.loads(self.workspace.read_text(encoding="utf-8"))["folders"],
            [
                {"path": "../Repositories/old"},
                {"path": "../Repositories/other"},
                {"path": "../Repositories/new"},
            ],
        )

    def test_an_add_whose_settings_file_is_its_workspace_file_does_not_wait_on_itself(
        self,
    ) -> None:
        self.settings = self.workspace
        results: list[tuple[int, str, str]] = []
        worker = threading.Thread(
            target=lambda: results.append(self.add()), daemon=True
        )
        worker.start()
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results[0][0], 0, results[0][2])
        data = json.loads(self.workspace.read_text(encoding="utf-8"))
        self.assertIn({"path": "../Repositories/new"}, data["folders"])
        self.assertEqual(data["permissions"]["additionalDirectories"], [str(self.new)])

    def test_an_add_refuses_a_lock_file_that_is_a_symlink_and_leaves_its_target(
        self,
    ) -> None:
        victim = self.home / "victim"
        victim.write_text("keep", encoding="utf-8")
        (self.workspace.resolve().parent / ".main.code-workspace.lock").symlink_to(
            victim
        )
        before = self.snapshot()
        with self.assertRaises(OSError):
            self.add()
        self.assertEqual(victim.read_text(encoding="utf-8"), "keep")
        self.assertEqual(self.snapshot(), before)

    def test_an_add_refuses_a_workspace_file_that_is_a_fifo_without_waiting(
        self,
    ) -> None:
        fifo = self.home / "fifo.code-workspace"
        os.mkfifo(fifo)
        self.workspace = fifo
        results: list[tuple[int, str, str]] = []
        worker = threading.Thread(
            target=lambda: results.append(self.add()), daemon=True
        )
        worker.start()
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(results[0][0], 2)
        self.assertIn("no regular file", results[0][2])

    def test_an_add_refuses_a_lock_file_that_is_a_fifo_without_waiting(self) -> None:
        os.mkfifo(self.workspace.resolve().parent / ".main.code-workspace.lock")
        before = self.snapshot()
        raised: list[BaseException] = []

        def run() -> None:
            try:
                self.add()
            except OSError as exc:
                raised.append(exc)

        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        worker.join(10)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(raised), 1)
        self.assertEqual(self.snapshot(), before)


if __name__ == "__main__":
    unittest.main()
