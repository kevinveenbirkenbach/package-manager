import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.publish import PublishError
from pkgmgr.cli.commands.publish import handle_publish
from tests.support.cli import context_of, repositories_of, run_cli
from tests.support.git_sandbox import AUTHOR, git, isolated_root
from tests.support.mirrors import pypi_checkout


class TestHandlePublish(unittest.TestCase):
    @patch("pkgmgr.cli.commands.publish.publish")
    def test_no_selected_repos(self, mock_publish):
        with self.assertRaises(SystemExit) as raised:
            handle_publish(args=object(), ctx=None, selected=[])

        self.assertEqual(raised.exception.code, 1)
        mock_publish.assert_not_called()


class PublishOutcomeTests(unittest.TestCase):
    def setUp(self):
        self.root = isolated_root(self, AUTHOR)
        self.repos = repositories_of("acme", "one", "two")
        for name, repo in zip(("one", "two"), self.repos):
            pypi_checkout(self._path(name))
            repo["mirrors"] = {"pypi": f"https://pypi.org/project/{name}/"}

    def _path(self, name):
        return Path(self.root, "github.com", "acme", name)

    def _publish(self, *argv):
        ctx = context_of(self.repos, self.root, self.root)
        return run_cli(["publish", *argv], ctx)

    def test_an_unusable_mirrors_file_fails_and_the_next_one_goes_on(self):
        mirrors = self._path("one") / "MIRRORS"
        several = "https://pypi.org/project/a/\nhttps://pypi.org/project/b/\n"
        for spoil in (
            lambda: mirrors.write_text(several, encoding="utf-8"),
            lambda: mirrors.write_bytes(b"\xff\n"),
            lambda: (mirrors.unlink(), mirrors.symlink_to(self._path("two"))),
        ):
            spoil()
            for selection in (("one", "two"), ("--all",)):
                with self.subTest(selection=selection):
                    code, out, err = self._publish(*selection, "--preview")

                    self.assertEqual(code, 1)
                    self.assertIn(f"one: {mirrors}", err)
                    self.assertIn("Publishing two for tag v1.0.0", out)

    def test_usable_files_succeed(self):
        code, out, _ = self._publish("--all", "--preview")

        self.assertEqual(code, 0)
        self.assertIn("Publishing one for tag v1.0.0", out)

    def test_a_failed_upload_fails_and_the_next_one_goes_on(self):
        uploaded = []

        def upload(target, *_args):
            if target.project == "one":
                raise PublishError("no network")
            uploaded.append(target.project)

        with patch("pkgmgr.actions.publish.workflow._upload", upload):
            code, _, err = self._publish("--all")

        self.assertEqual((code, uploaded), (1, ["two"]))
        self.assertIn("one: no network", err)

    def test_a_version_that_is_not_there_fails_and_the_way_on_names_it(self):
        git(str(self._path("two")), "tag", "v0.9.0")

        code, out, err = self._publish("one", "two", "--release", "v0.9.0", "--preview")

        self.assertEqual(code, 1)
        self.assertIn("one: v0.9.0 is no version tag of the commit", err)
        self.assertIn("Publishing two for tag v0.9.0", out)

        with patch("pkgmgr.actions.publish.workflow._upload"):
            code, _, err = self._publish("one", "two", "--release", "v0.9.0")

        self.assertEqual(code, 1)
        only = "pkgmgr publish github.com/acme/one --release v0.9.0"
        self.assertIn(f"  {only}\n", err)

    def test_a_directory_without_a_commit_is_named(self):
        shutil.rmtree(self._path("one") / ".git")

        code, out, err = self._publish("--all", "--preview")

        self.assertEqual(code, 1)
        self.assertIn("one: ", err)
        self.assertIn("Publishing two for tag v1.0.0", out)


if __name__ == "__main__":
    unittest.main()
