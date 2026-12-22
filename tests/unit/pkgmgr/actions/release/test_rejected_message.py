from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.release.files.changelog_lint import ChangelogLintError
from pkgmgr.actions.release.options import ReleaseOptions
from pkgmgr.actions.release.workflow import release
from pkgmgr.core.version.semver import SemVer

WORKFLOW = "pkgmgr.actions.release.workflow"
PYPROJECT = '[project]\nname = "demo"\nversion = "1.2.3"\n'
CHANGELOG = "# Changelog\n\n## [1.2.3] - 2026-01-01\n\nFirst\n"


class TestRejectedMessage(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pyproject = Path(tmp.name, "pyproject.toml")
        self.changelog = Path(tmp.name, "CHANGELOG.md")
        self.pyproject.write_text(PYPROJECT)
        self.changelog.write_text(CHANGELOG)

    def _release(self, message: str) -> None:
        options = ReleaseOptions(
            pyproject_path=str(self.pyproject),
            changelog_path=str(self.changelog),
            message=message,
            force=True,
            expect_tree=None,
        )
        with (
            patch(f"{WORKFLOW}.get_current_branch", return_value="main"),
            patch(f"{WORKFLOW}.refuse_unsafe_config"),
            patch(f"{WORKFLOW}.ensure_clean_and_synced"),
            patch(
                f"{WORKFLOW}.determine_current_version", return_value=SemVer(1, 2, 3)
            ),
            patch(f"{WORKFLOW}._commit_tag_push"),
            patch(f"{WORKFLOW}._move_latest"),
            patch(
                "pkgmgr.actions.release.files.changelog_lint.shutil.which",
                return_value=None,
            ),
            redirect_stdout(io.StringIO()),
        ):
            release(options)

    def test_a_rejected_message_leaves_every_file_untouched(self) -> None:
        with self.assertRaises(ChangelogLintError):
            self._release("* a list item the changelog style rejects")

        self.assertEqual(self.pyproject.read_text(), PYPROJECT)
        self.assertEqual(self.changelog.read_text(), CHANGELOG)

    def test_a_pyproject_without_a_version_leaves_every_file_untouched(self) -> None:
        unversioned = '[project]\nname = "demo"\n'
        self.pyproject.write_text(unversioned)

        with self.assertRaises(RuntimeError):
            self._release("- a list item")

        self.assertEqual(self.pyproject.read_text(), unversioned)
        self.assertEqual(self.changelog.read_text(), CHANGELOG)

    def test_an_accepted_message_bumps_version_and_changelog(self) -> None:
        self._release("- a list item")

        self.assertIn('version = "1.2.4"', self.pyproject.read_text())
        self.assertIn("## [1.2.4]", self.changelog.read_text())


if __name__ == "__main__":
    unittest.main()
