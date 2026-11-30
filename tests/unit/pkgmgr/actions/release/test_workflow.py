from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.release.git_ops import ensure_head_tree
from pkgmgr.actions.release.workflow import _release_impl, release

TREE = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
OTHER = "0" * 40


class TestWorkflowReleaseEntryPoint(unittest.TestCase):
    @patch("pkgmgr.actions.release.workflow._release_impl")
    def test_release_preview_calls_impl_preview_only(self, mock_impl) -> None:
        release(preview=True, force=False, close=False, expect_tree=None)

        mock_impl.assert_called_once()
        kwargs = mock_impl.call_args.kwargs
        self.assertTrue(kwargs["preview"])
        self.assertFalse(kwargs["force"])

    @patch("pkgmgr.actions.release.workflow._release_impl")
    @patch("pkgmgr.actions.release.workflow.sys.stdin.isatty", return_value=False)
    def test_release_non_interactive_runs_real_without_confirmation(
        self, _mock_isatty, mock_impl
    ) -> None:
        release(preview=False, force=False, close=False, expect_tree=None)

        mock_impl.assert_called_once()
        kwargs = mock_impl.call_args.kwargs
        self.assertFalse(kwargs["preview"])

    @patch("pkgmgr.actions.release.workflow._release_impl")
    def test_release_force_runs_real_without_confirmation(self, mock_impl) -> None:
        release(preview=False, force=True, close=False, expect_tree=None)

        mock_impl.assert_called_once()
        kwargs = mock_impl.call_args.kwargs
        self.assertFalse(kwargs["preview"])
        self.assertTrue(kwargs["force"])

    @patch("pkgmgr.actions.release.workflow._release_impl")
    @patch(
        "pkgmgr.actions.release.workflow.confirm_proceed_release", return_value=False
    )
    @patch("pkgmgr.actions.release.workflow.sys.stdin.isatty", return_value=True)
    def test_release_interactive_decline_runs_only_preview(
        self, _mock_isatty, _mock_confirm, mock_impl
    ) -> None:
        release(preview=False, force=False, close=False, expect_tree=None)

        # interactive path: preview first, then decline => only one call
        self.assertEqual(mock_impl.call_count, 1)
        self.assertTrue(mock_impl.call_args_list[0].kwargs["preview"])

    @patch("pkgmgr.actions.release.workflow._release_impl")
    @patch("pkgmgr.actions.release.workflow.confirm_proceed_release", return_value=True)
    @patch("pkgmgr.actions.release.workflow.sys.stdin.isatty", return_value=True)
    def test_release_interactive_accept_runs_preview_then_real(
        self, _mock_isatty, _mock_confirm, mock_impl
    ) -> None:
        release(preview=False, force=False, close=False, expect_tree=None)

        self.assertEqual(mock_impl.call_count, 2)
        self.assertTrue(mock_impl.call_args_list[0].kwargs["preview"])
        self.assertFalse(mock_impl.call_args_list[1].kwargs["preview"])

    @patch("pkgmgr.actions.release.workflow._release_impl")
    @patch("pkgmgr.actions.release.workflow.confirm_proceed_release", return_value=True)
    @patch("pkgmgr.actions.release.workflow.sys.stdin.isatty", return_value=True)
    def test_release_passes_expect_tree_to_preview_and_real(
        self, _mock_isatty, _mock_confirm, mock_impl
    ) -> None:
        release(preview=False, force=False, close=False, expect_tree=TREE)

        self.assertEqual(
            [c.kwargs["expect_tree"] for c in mock_impl.call_args_list], [TREE, TREE]
        )


class TestReleaseExpectTree(unittest.TestCase):
    @patch("pkgmgr.actions.release.workflow.update_pyproject_version")
    @patch("pkgmgr.actions.release.workflow.ensure_clean_and_synced")
    @patch("pkgmgr.actions.release.workflow.refuse_unsafe_config")
    @patch("pkgmgr.actions.release.workflow.get_current_branch", return_value="main")
    @patch("pkgmgr.actions.release.git_ops.run", return_value=OTHER)
    def test_tree_mismatch_after_pull_stops_before_any_write(
        self, mock_run, _branch, _refuse, mock_sync, mock_write
    ) -> None:
        with redirect_stdout(io.StringIO()), self.assertRaises(RuntimeError) as cm:
            _release_impl(preview=False, force=True, expect_tree=TREE)

        mock_sync.assert_called_once()
        mock_run.assert_called_once_with(["rev-parse", "HEAD^{tree}"])
        mock_write.assert_not_called()
        self.assertIn(TREE, str(cm.exception))

    @patch("pkgmgr.actions.release.workflow.retry_release")
    @patch("pkgmgr.actions.release.git_ops.run", return_value=OTHER)
    def test_retry_with_other_tree_pushes_nothing(self, _mock_run, mock_retry) -> None:
        with self.assertRaises(RuntimeError):
            release(retry=True, preview=False, expect_tree=TREE)

        mock_retry.assert_not_called()

    @patch("pkgmgr.actions.release.git_ops.run", return_value=TREE)
    def test_matching_tree_passes(self, mock_run) -> None:
        ensure_head_tree(TREE)

        mock_run.assert_called_once_with(["rev-parse", "HEAD^{tree}"])

    @patch("pkgmgr.actions.release.git_ops.run")
    def test_no_expected_tree_reads_nothing(self, mock_run) -> None:
        ensure_head_tree(None)

        mock_run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
