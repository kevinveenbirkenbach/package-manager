from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.release.closing import Released
from pkgmgr.actions.release.options import ReleaseOptions
from pkgmgr.actions.release.push import retry_release
from pkgmgr.actions.release.workflow import release
from pkgmgr.core.git import GitRunError

WORKFLOW = "pkgmgr.actions.release.workflow"
RETRY = "pkgmgr.actions.release.push.retry"


class TestReleaseRetry(unittest.TestCase):
    def test_a_retry_only_retries(self) -> None:
        for options in (
            ReleaseOptions(retry=True, expect_tree=None),
            ReleaseOptions(retry=True, preview=True, expect_tree=None),
            ReleaseOptions(
                retry=True,
                release_type="major",
                message="ignored body",
                force=True,
                expect_tree=None,
            ),
        ):
            with (
                self.subTest(options=options),
                patch(f"{WORKFLOW}.retry_release") as retry,
                patch(f"{WORKFLOW}._release_impl") as impl,
            ):
                release(options)

                retry.assert_called_once_with(options)
                impl.assert_not_called()

    def test_the_branch_is_closed_after_a_real_retry_only(self) -> None:
        for preview, closed in ((False, 1), (True, 0)):
            with (
                self.subTest(preview=preview),
                patch(f"{WORKFLOW}.retry_release"),
                patch(f"{WORKFLOW}.close_released_branch") as close,
            ):
                release(
                    ReleaseOptions(
                        retry=True, close=True, preview=preview, expect_tree=None
                    )
                )

                self.assertEqual(close.call_count, closed)


class TestRetryRelease(unittest.TestCase):
    def test_the_highest_tag_of_head_goes_to_main_without_a_branch(self) -> None:
        options = ReleaseOptions(retry=True, expect_tree=None)
        with (
            patch(
                "pkgmgr.actions.release.closing.get_current_branch",
                side_effect=GitRunError("detached"),
            ),
            patch(f"{RETRY}.head_semver_tags", return_value=["v1.9.0", "v1.10.0"]),
            patch(f"{RETRY}.push_release") as push,
            redirect_stdout(io.StringIO()),
        ):
            retry_release(options)

        push.assert_called_once_with(Released("v1.10.0", "main"), options, None)


if __name__ == "__main__":
    unittest.main()
