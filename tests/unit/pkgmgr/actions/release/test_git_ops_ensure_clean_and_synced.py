from __future__ import annotations

import unittest
from unittest.mock import call, patch

from pkgmgr.actions.release.git_ops import ensure_clean_and_synced


@patch("pkgmgr.actions.release.git_ops.run", return_value="")
class TestEnsureCleanAndSynced(unittest.TestCase):
    @patch("pkgmgr.actions.release.git_ops.ff_to_upstream")
    @patch("pkgmgr.actions.release.git_ops.fetch")
    @patch("pkgmgr.actions.release.git_ops.get_upstream_remote")
    @patch("pkgmgr.actions.release.git_ops.list_remotes", new=list)
    def test_no_upstream_skips(
        self,
        mock_get_upstream_remote,
        mock_fetch,
        mock_ff_to_upstream,
        _mock_run,
    ) -> None:
        mock_get_upstream_remote.return_value = None

        ensure_clean_and_synced(preview=False)

        mock_fetch.assert_not_called()
        mock_ff_to_upstream.assert_not_called()

    @patch("pkgmgr.actions.release.git_ops.ff_to_upstream")
    @patch("pkgmgr.actions.release.git_ops.fetch")
    @patch("pkgmgr.actions.release.git_ops.get_upstream_remote")
    def test_preview_calls_commands_with_preview_true(
        self,
        mock_get_upstream_remote,
        mock_fetch,
        mock_ff_to_upstream,
        _mock_run,
    ) -> None:
        mock_get_upstream_remote.return_value = "origin"

        ensure_clean_and_synced(preview=True)

        mock_fetch.assert_called_once_with(
            remote="origin",
            prune=True,
            tags=True,
            force=True,
            preview=True,
        )
        mock_ff_to_upstream.assert_called_once_with(cwd=".", preview=True)

    @patch("pkgmgr.actions.release.git_ops.ff_to_upstream")
    @patch("pkgmgr.actions.release.git_ops.fetch")
    @patch("pkgmgr.actions.release.git_ops.get_upstream_remote")
    def test_real_calls_commands_with_preview_false(
        self,
        mock_get_upstream_remote,
        mock_fetch,
        mock_ff_to_upstream,
        _mock_run,
    ) -> None:
        mock_get_upstream_remote.return_value = "origin"

        ensure_clean_and_synced(preview=False)

        mock_fetch.assert_called_once_with(
            remote="origin",
            prune=True,
            tags=True,
            force=True,
            preview=False,
        )
        mock_ff_to_upstream.assert_called_once_with(cwd=".", preview=False)

    @patch("pkgmgr.actions.release.git_ops.ff_to_upstream")
    @patch("pkgmgr.actions.release.git_ops.fetch")
    @patch("pkgmgr.actions.release.git_ops.get_upstream_remote")
    def test_other_upstream_remote_is_fetched_before_the_fast_forward(
        self,
        mock_get_upstream_remote,
        mock_fetch,
        mock_ff_to_upstream,
        _mock_run,
    ) -> None:
        mock_get_upstream_remote.return_value = "upstream"

        ensure_clean_and_synced(preview=False)

        self.assertEqual(
            mock_fetch.call_args_list,
            [
                call(remote="origin", prune=True, tags=True, force=True, preview=False),
                call(remote="upstream", preview=False),
            ],
        )
        mock_ff_to_upstream.assert_called_once_with(cwd=".", preview=False)

    @patch("pkgmgr.actions.release.git_ops.ff_to_upstream")
    @patch("pkgmgr.actions.release.git_ops.fetch")
    @patch("pkgmgr.actions.release.git_ops.get_upstream_remote")
    def test_tracked_changes_refuse_before_any_sync(
        self,
        mock_get_upstream_remote,
        mock_fetch,
        mock_ff_to_upstream,
        mock_run,
    ) -> None:
        mock_run.return_value = " M src/app.py"

        with self.assertRaises(RuntimeError) as cm:
            ensure_clean_and_synced(preview=True)

        self.assertIn("src/app.py", str(cm.exception))
        mock_run.assert_called_once_with(
            ["status", "--porcelain", "--untracked-files=no"]
        )
        mock_get_upstream_remote.assert_not_called()
        mock_fetch.assert_not_called()
        mock_ff_to_upstream.assert_not_called()


if __name__ == "__main__":
    unittest.main()
