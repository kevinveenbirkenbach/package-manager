import os
import shutil
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.publish import PublishError
from pkgmgr.cli.commands.publish import handle_publish
from pkgmgr.cli.context import CLIContext
from tests.support.cli import run_cli
from tests.support.git_sandbox import AUTHOR, git, isolated_root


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
        self.repos = [
            {"provider": "github.com", "account": "acme", "repository": name}
            for name in ("one", "two")
        ]
        for name in ("one", "two"):
            repo = self._path(name)
            repo.mkdir(parents=True)
            git(str(repo), "init", "-b", "main")
            text = f"https://pypi.org/project/{name}/\n"
            (repo / "MIRRORS").write_text(text, encoding="utf-8")
            git(str(repo), "add", "MIRRORS")
            git(str(repo), "commit", "-m", "init")
            git(str(repo), "tag", "v1.0.0")

    def _path(self, name):
        return Path(self.root, "github.com", "acme", name)

    def _publish(self, *argv):
        ctx = CLIContext(
            config_merged={"repositories": self.repos},
            repositories_base_dir=self.root,
            all_repositories=self.repos,
            binaries_dir=os.path.join(self.root, "bin"),
            user_config_path=os.path.join(self.root, "config.yaml"),
        )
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

    def test_a_directory_without_a_commit_is_named(self):
        shutil.rmtree(self._path("one") / ".git")

        code, out, err = self._publish("--all", "--preview")

        self.assertEqual(code, 1)
        self.assertIn("one: ", err)
        self.assertIn("Publishing two for tag v1.0.0", out)


if __name__ == "__main__":
    unittest.main()
