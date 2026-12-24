from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli.commands.release import handle_release

WORKFLOW = "pkgmgr.actions.release.workflow"


def released(_options, publish) -> None:
    if publish:
        publish("v0.0.1")


def _patch_release(**given) -> SimpleNamespace:
    """
    Args:
        given: options that differ from a patch release without any.
    """
    options = {
        "list": False,
        "release_type": "patch",
        "message": None,
        "preview": False,
        "force": False,
        "close": False,
        "no_publish": False,
    }
    return SimpleNamespace(**{**options, **given})


class TestCLIReleasePublishHook(unittest.TestCase):
    def _ctx(self) -> SimpleNamespace:
        # Minimal CLIContext shape used by handle_release
        return SimpleNamespace(
            repositories_base_dir="/tmp",
            all_repositories=[],
        )

    def test_release_runs_publish_by_default_and_respects_tty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = {"directory": td}

            with (
                patch(
                    "pkgmgr.cli.commands.release.run_release", side_effect=released
                ) as m_release,
                patch("pkgmgr.cli.commands.release.run_publish") as m_publish,
                patch(
                    "pkgmgr.cli.commands.release.sys.stdin.isatty", return_value=False
                ),
            ):
                handle_release(args=_patch_release(), ctx=self._ctx(), selected=[repo])

            m_release.assert_called_once()
            m_publish.assert_called_once()

            _, kwargs = m_publish.call_args
            self.assertEqual(kwargs["repo"], repo)
            self.assertEqual(kwargs["repo_dir"], td)
            self.assertFalse(kwargs["interactive"])
            self.assertFalse(kwargs["allow_prompt"])

    def test_release_skips_publish_when_no_publish_flag_set(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            args = _patch_release(no_publish=True)

            with (
                patch(
                    "pkgmgr.cli.commands.release.run_release", side_effect=released
                ) as m_release,
                patch("pkgmgr.cli.commands.release.run_publish") as m_publish,
            ):
                handle_release(args=args, ctx=self._ctx(), selected=[{"directory": td}])

            m_release.assert_called_once()
            m_publish.assert_not_called()

    def _answer(self, confirmed: bool) -> tuple[bool, int, int]:
        """
        Args:
            confirmed: the answer to the question after the preview.

        Returns:
            Whether nothing but the preview ran, how often it was published,
            and the exit code.
        """
        code = 0
        with (
            tempfile.TemporaryDirectory() as td,
            patch(f"{WORKFLOW}._release_impl") as run,
            patch(f"{WORKFLOW}.confirm_proceed_release", return_value=confirmed),
            patch("pkgmgr.cli.commands.release.run_publish") as publish,
            patch("sys.stdin.isatty", return_value=True),
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            repo = {"directory": td}
            try:
                handle_release(args=_patch_release(), ctx=self._ctx(), selected=[repo])
            except SystemExit as stopped:
                code = stopped.code
        return run.call_args.args[0].preview, publish.call_count, code

    def test_declined_release_publishes_nothing_and_fails(self) -> None:
        self.assertEqual(self._answer(confirmed=False), (True, 0, 1))

    def test_confirmed_release_publishes(self) -> None:
        self.assertEqual(self._answer(confirmed=True), (False, 1, 0))


if __name__ == "__main__":
    unittest.main()
