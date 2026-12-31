from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.lock import write_atomic


class WriteAtomicTests(unittest.TestCase):
    def test_a_refused_permission_leaves_no_open_file_and_nothing_behind(self) -> None:
        opened: list[int] = []

        def refuse(descriptor: int, _mode: int) -> None:
            opened.append(descriptor)
            raise PermissionError("refused")

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "report")
            path.write_text("old", encoding="utf-8")
            with (
                patch.object(os, "fchmod", refuse),
                self.assertRaises(PermissionError),
            ):
                write_atomic(str(path), "new", mode=0o600)
            left = {
                file.name: file.read_text("utf-8") for file in path.parent.iterdir()
            }

        self.assertEqual(left, {"report": "old"})
        (descriptor,) = opened
        with self.assertRaises(OSError):
            os.fstat(descriptor)


if __name__ == "__main__":
    unittest.main()
