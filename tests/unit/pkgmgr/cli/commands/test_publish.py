import io
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli.commands.publish import handle_publish


class TestHandlePublish(unittest.TestCase):
    @patch("pkgmgr.cli.commands.publish.publish")
    def test_no_selected_repos(self, mock_publish):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            handle_publish(args=object(), ctx=None, selected=[])

        self.assertEqual(raised.exception.code, 1)
        mock_publish.assert_not_called()
        self.assertTrue(err.getvalue().strip())

    def _publish_failing_with(self, error: Exception) -> tuple[int, str]:
        repo = {"provider": "github.com", "account": "alice", "repository": "demo"}
        ctx = SimpleNamespace(repositories_base_dir="/base", all_repositories=[repo])
        err = io.StringIO()
        with (
            patch("pkgmgr.cli.commands.publish.publish", side_effect=error),
            patch("pkgmgr.cli.commands.publish.os.path.isdir", return_value=True),
            redirect_stdout(io.StringIO()),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as raised,
        ):
            handle_publish(args=SimpleNamespace(), ctx=ctx, selected=[repo])
        return raised.exception.code, err.getvalue()

    def test_a_refused_publish_names_the_repository_without_a_traceback(self):
        code, err = self._publish_failing_with(RuntimeError("two PyPI mirrors"))

        self.assertEqual(code, 1)
        self.assertIn("demo", err)
        self.assertIn("two PyPI mirrors", err)

    def test_a_failed_upload_names_the_repository_without_a_traceback(self):
        code, err = self._publish_failing_with(
            subprocess.CalledProcessError(1, ["python", "-m", "twine", "upload"])
        )

        self.assertEqual(code, 1)
        self.assertIn("demo", err)
