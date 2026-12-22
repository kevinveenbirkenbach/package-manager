from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from pkgmgr.actions.release.files import update_changelog, update_debian_changelog

LATIN1_HISTORY = "## [1.0.0] - 2026-01-01\n\nCaf\u00e9 release\n".encode("latin-1")


class TestUnreadableChangelogs(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name, "changelog")
        self.path.write_bytes(LATIN1_HISTORY)

    def test_an_undecodable_changelog_keeps_its_history(self) -> None:
        with redirect_stdout(io.StringIO()):
            body = update_changelog(str(self.path), "2.0.0", message="Fix things")

        self.assertEqual(self.path.read_bytes(), LATIN1_HISTORY)
        self.assertEqual(body, "Fix things")

    def test_an_undecodable_debian_changelog_gains_the_entry(self) -> None:
        with redirect_stdout(io.StringIO()):
            update_debian_changelog(str(self.path), "demo", "2.0.0", message="Fix")

        written = self.path.read_bytes()
        self.assertTrue(written.startswith(b"demo (2.0.0-1) "))
        self.assertTrue(written.endswith(LATIN1_HISTORY))

    def test_a_preview_announces_an_entry_only_when_one_is_written(self) -> None:
        def run(preview: bool) -> str:
            out = io.StringIO()
            with redirect_stdout(out):
                update_changelog(
                    str(self.path), "2.0.0", message="Fix things", preview=preview
                )
            return out.getvalue()

        announced = "Would insert" in run(preview=True)
        run(preview=False)

        self.assertEqual(announced, self.path.read_bytes() != LATIN1_HISTORY)

    def test_a_readable_changelog_gains_the_entry_above_its_history(self) -> None:
        self.path.write_text("# Changelog\n\n## [1.0.0] - 2026-01-01\n\nFirst\n")

        with redirect_stdout(io.StringIO()):
            update_changelog(str(self.path), "2.0.0", message="Fix things")

        text = self.path.read_text()
        self.assertLess(text.index("Fix things"), text.index("First"))

    def test_a_missing_changelog_is_created(self) -> None:
        os.remove(self.path)

        with redirect_stdout(io.StringIO()):
            update_changelog(str(self.path), "2.0.0", message="Fix things")

        self.assertIn("Fix things", self.path.read_text())


if __name__ == "__main__":
    unittest.main()
