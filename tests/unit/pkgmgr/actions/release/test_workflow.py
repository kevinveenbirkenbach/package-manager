from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.release.files.changelog_lint import ChangelogLintError
from pkgmgr.actions.release.git_ops import ensure_head_tree
from pkgmgr.actions.release.options import ReleaseOptions
from pkgmgr.actions.release.workflow import _release_impl, release
from pkgmgr.core.version.semver import SemVer

TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
OTHER = "0" * 40
WORKFLOW = "pkgmgr.actions.release.workflow"
GIT_OPS_RUN = "pkgmgr.actions.release.git_ops.run"
PYPROJECT = '[project]\nname = "demo"\nversion = "1.2.3"\n'
CHANGELOG = "# Changelog\n\n## [1.2.3] - 2026-01-01\n\nFirst\n"


class TestWorkflowReleaseEntryPoint(unittest.TestCase):
    @patch(f"{WORKFLOW}._release_impl")
    def test_release_preview_calls_impl_preview_only(self, mock_impl) -> None:
        release(ReleaseOptions(preview=True, expect_tree=None))

        mock_impl.assert_called_once()
        options = mock_impl.call_args.args[0]
        self.assertTrue(options.preview)
        self.assertFalse(options.force)

    @patch(f"{WORKFLOW}._release_impl")
    @patch(f"{WORKFLOW}.sys.stdin.isatty", return_value=False)
    def test_release_non_interactive_runs_real_without_confirmation(
        self, _mock_isatty, mock_impl
    ) -> None:
        release(ReleaseOptions(expect_tree=None))

        mock_impl.assert_called_once()
        self.assertFalse(mock_impl.call_args.args[0].preview)

    @patch(f"{WORKFLOW}._release_impl")
    def test_release_force_runs_real_without_confirmation(self, mock_impl) -> None:
        release(ReleaseOptions(force=True, expect_tree=None))

        mock_impl.assert_called_once()
        options = mock_impl.call_args.args[0]
        self.assertFalse(options.preview)
        self.assertTrue(options.force)

    @patch(f"{WORKFLOW}._release_impl")
    @patch(f"{WORKFLOW}.confirm_proceed_release", return_value=False)
    @patch(f"{WORKFLOW}.sys.stdin.isatty", return_value=True)
    def test_release_interactive_decline_runs_only_preview(
        self, _mock_isatty, _mock_confirm, mock_impl
    ) -> None:
        release(ReleaseOptions(expect_tree=None))

        self.assertEqual(mock_impl.call_count, 1)
        self.assertTrue(mock_impl.call_args_list[0].args[0].preview)

    @patch(f"{WORKFLOW}._release_impl")
    @patch(f"{WORKFLOW}.confirm_proceed_release", return_value=True)
    @patch(f"{WORKFLOW}.sys.stdin.isatty", return_value=True)
    def test_release_interactive_accept_runs_preview_then_real(
        self, _mock_isatty, _mock_confirm, mock_impl
    ) -> None:
        release(ReleaseOptions(expect_tree=None))

        self.assertEqual(mock_impl.call_count, 2)
        self.assertTrue(mock_impl.call_args_list[0].args[0].preview)
        self.assertFalse(mock_impl.call_args_list[1].args[0].preview)

    @patch(f"{WORKFLOW}._release_impl")
    @patch(f"{WORKFLOW}.confirm_proceed_release", return_value=True)
    @patch(f"{WORKFLOW}.sys.stdin.isatty", return_value=True)
    def test_release_passes_expect_tree_to_preview_and_real(
        self, _mock_isatty, _mock_confirm, mock_impl
    ) -> None:
        release(ReleaseOptions(expect_tree=TREE))

        self.assertEqual(
            [c.args[0].expect_tree for c in mock_impl.call_args_list], [TREE, TREE]
        )


class TestReleaseExpectTree(unittest.TestCase):
    def test_tree_mismatch_after_pull_stops_before_any_write(self) -> None:
        with (
            patch(f"{WORKFLOW}.get_current_branch", return_value="main"),
            patch(f"{WORKFLOW}.refuse_unsafe_config"),
            patch(f"{WORKFLOW}.ensure_clean_and_synced") as mock_sync,
            patch(f"{WORKFLOW}.update_pyproject_version") as mock_write,
            patch(GIT_OPS_RUN, return_value=OTHER) as mock_run,
            redirect_stdout(io.StringIO()),
            self.assertRaises(RuntimeError) as cm,
        ):
            _release_impl(ReleaseOptions(force=True, expect_tree=TREE))

        mock_sync.assert_called_once()
        mock_run.assert_called_once_with(["rev-parse", "HEAD^{tree}"])
        mock_write.assert_not_called()
        self.assertIn(TREE, str(cm.exception))

    def test_untracked_release_input_stops_before_any_write(self) -> None:
        workdir = tempfile.TemporaryDirectory()
        self.addCleanup(workdir.cleanup)
        pyproject = os.path.join(workdir.name, "pyproject.toml")
        flake = os.path.join(workdir.name, "flake.nix")
        for path in (pyproject, flake):
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("")
        options = ReleaseOptions(
            pyproject_path=pyproject,
            changelog_path=os.path.join(workdir.name, "CHANGELOG.md"),
            force=True,
            expect_tree=TREE,
        )

        with (
            patch(f"{WORKFLOW}.get_current_branch", return_value="main"),
            patch(f"{WORKFLOW}.refuse_unsafe_config"),
            patch(f"{WORKFLOW}.ensure_clean_and_synced"),
            patch(f"{WORKFLOW}.update_pyproject_version") as mock_write,
            patch(GIT_OPS_RUN, side_effect=[TREE, "flake.nix"]) as mock_run,
            redirect_stdout(io.StringIO()),
            self.assertRaises(RuntimeError) as cm,
        ):
            _release_impl(options)

        mock_run.assert_called_with(["ls-files", "--others", "--", pyproject, flake])
        mock_write.assert_not_called()
        self.assertIn("flake.nix", str(cm.exception))

    @patch(f"{WORKFLOW}.retry_release")
    @patch(GIT_OPS_RUN, return_value=OTHER)
    def test_retry_with_other_tree_pushes_nothing(self, _mock_run, mock_retry) -> None:
        with self.assertRaises(RuntimeError):
            release(ReleaseOptions(retry=True, expect_tree=TREE))

        mock_retry.assert_not_called()

    @patch(GIT_OPS_RUN, return_value=TREE)
    def test_matching_tree_passes(self, mock_run) -> None:
        ensure_head_tree(TREE)

        mock_run.assert_called_once_with(["rev-parse", "HEAD^{tree}"])

    @patch(GIT_OPS_RUN)
    def test_no_expected_tree_reads_nothing(self, mock_run) -> None:
        ensure_head_tree(None)

        mock_run.assert_not_called()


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
