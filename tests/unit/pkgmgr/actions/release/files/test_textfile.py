from __future__ import annotations

import resource
import tempfile
import unittest
from pathlib import Path

from pkgmgr.actions.release.files.textfile import write_text

OLD = "old\n" * 1000


class TestWriteText(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.file = self.folder / "CHANGELOG.md"
        self.file.write_text(OLD, encoding="utf-8")

    def _names(self) -> list[str]:
        return sorted(path.name for path in self.folder.iterdir())

    def test_a_disk_without_room_leaves_the_file_as_it_was(self) -> None:
        soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
        self.addCleanup(resource.setrlimit, resource.RLIMIT_FSIZE, (soft, hard))
        resource.setrlimit(resource.RLIMIT_FSIZE, (len(OLD) // 2, hard))

        for path in (self.file, self.folder / "new.md"):
            with self.subTest(path=path.name), self.assertRaises(OSError):
                write_text(str(path), f"new\n{OLD}")

        self.assertEqual(self.file.read_text(encoding="utf-8"), OLD)
        self.assertEqual(self._names(), ["CHANGELOG.md"])

    def test_a_link_and_the_mode_of_the_file_stay(self) -> None:
        self.file.chmod(0o640)
        link = self.folder / "link.md"
        link.symlink_to("CHANGELOG.md")

        write_text(str(link), "new\n")

        self.assertTrue(link.is_symlink())
        self.assertEqual(self.file.read_text(encoding="utf-8"), "new\n")
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self._names(), ["CHANGELOG.md", "link.md"])


if __name__ == "__main__":
    unittest.main()
