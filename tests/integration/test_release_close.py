from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.publish import PublishError
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser
from tests.integration.repository.test_push_mirror_leases import SignedRemotesCase, git

PYPROJECT = '[project]\nname = "proj"\nversion = "0.0.0"\n'
PYPI = "https://pypi.org/project/proj/"
TAG = "refs/tags/v0.0.1"


class Terminal(io.StringIO):
    def isatty(self) -> bool:
        return True


class ReleaseCloseTests(SignedRemotesCase):
    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.repo)
        git(self.repo, "switch", "-q", "-c", "feat")
        for name, text in (
            ("pyproject.toml", PYPROJECT),
            ("CHANGELOG.md", "# Changelog\n"),
            ("MIRRORS", f"pypi {PYPI}\n"),
        ):
            Path(self.repo, name).write_text(text, encoding="utf-8")
            git(self.repo, "add", name)
        git(self.repo, "commit", "-q", "-S", "-m", "project")
        git(self.repo, "push", "-q", "-u", "origin", "feat")
        self.uploads: list[str] = []
        upload = patch(
            "pkgmgr.actions.publish.workflow._upload",
            side_effect=lambda *_args: self.uploads.append(self._branch()),
        )
        upload.start()
        self.addCleanup(upload.stop)

    def _branch(self) -> str:
        return git(self.repo, "symbolic-ref", "--short", "HEAD")

    def _release(self, *options: str, typed: str | None = None) -> tuple[int, str]:
        """
        Args:
            options: what follows `release patch -m Fix`.
            typed: what the user types at a terminal, None without one.

        Returns:
            The exit code and everything printed.
        """
        entry = {
            "provider": "github.com",
            "account": "me",
            "repository": "proj",
            "directory": self.repo,
        }
        ctx = CLIContext(
            config_merged={"repositories": [entry]},
            repositories_base_dir=os.path.join(self.root, "base"),
            all_repositories=[entry],
            binaries_dir=os.path.join(self.root, "bin"),
            user_config_path=os.path.join(self.root, "config.yaml"),
        )
        args = create_parser("pkgmgr").parse_args(
            ["release", "patch", "-m", "Fix", *options]
        )
        stdin = io.StringIO() if typed is None else Terminal(typed)
        code = 0
        with (
            patch("sys.stdin", stdin),
            redirect_stdout(io.StringIO()) as out,
            redirect_stderr(out),
        ):
            try:
                dispatch_command(args, ctx)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue()

    def _assert_closed(self) -> None:
        self.assertEqual(self._branch(), "main")
        self.assertEqual(git(self.repo, "branch", "--list", "feat"), "")
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), "")
        git(self.canonical, "merge-base", "--is-ancestor", TAG, "refs/heads/main")

    def _assert_only_released(self) -> None:
        self.assertNotEqual(self._tip(self.canonical, TAG), "")
        self.assertEqual(self.uploads, ["feat"])
        self.assertEqual(self._branch(), "feat")
        self.assertNotEqual(self._tip(self.canonical, "refs/heads/feat"), "")
        self.assertEqual(self._tip(self.canonical), self.init)

    def test_the_release_is_published_before_the_branch_is_closed(self) -> None:
        code, out = self._release("--close", "--force")

        self.assertEqual(code, 0, out)
        self.assertNotIn("[y/N]", out)
        self.assertEqual(self.uploads, ["feat"])
        self._assert_closed()

    def test_one_question_says_what_closing_does(self) -> None:
        code, out = self._release("--close", typed="y\ny\n")

        self.assertEqual(code, 0, out)
        question = out.rpartition("[y/N]")[0].rpartition("\n")[2]
        for word in ("feat", "Merge", "main", "delete", "origin"):
            self.assertIn(word, question)
        self.assertEqual(self.uploads, ["feat"])
        self._assert_closed()

    def test_without_a_yes_the_release_stays_and_the_branch_too(self) -> None:
        for typed in ("y\nn\n", "y\n", None):
            with self.subTest(typed=typed):
                self.uploads.clear()

                code, out = self._release("--close", typed=typed)

                self.assertEqual(code, 1, out)
                self.assertIn("release is done", out)
                self.assertIn("pkgmgr branch close feat", out)
                self._assert_only_released()

    def test_a_failed_close_fails_after_the_release(self) -> None:
        with patch(
            "pkgmgr.actions.release.workflow.close_branch",
            side_effect=RuntimeError("origin has other commits"),
        ):
            code, out = self._release("--close", "--force")

        self.assertEqual(code, 1)
        self.assertIn("release is done", out)
        self.assertIn("origin has other commits", out)
        self._assert_only_released()

    def test_a_failed_upload_keeps_the_release_and_the_branch(self) -> None:
        with patch(
            "pkgmgr.actions.publish.workflow._upload",
            side_effect=PublishError("no network"),
        ):
            code, out = self._release("--close", "--force")

        self.assertEqual(code, 1, out)
        for part in ("release is done", "branch stays", "pkgmgr publish", "no network"):
            self.assertIn(part, out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")
        self.assertEqual(self._branch(), "feat")
        self.assertEqual(self._tip(self.canonical), self.init)

    def test_a_no_to_the_release_changes_nothing(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")

        self.assertEqual(self._release("--close", typed="n\n")[0], 1)

        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual((self.uploads, self._tip(self.canonical, TAG)), ([], ""))

    def test_a_preview_names_the_question_and_keeps_the_branch(self) -> None:
        code, out = self._release("--close", "--preview")

        self.assertEqual(code, 0)
        self.assertIn("Would ask", out)
        self.assertEqual(self._branch(), "feat")
        self.assertEqual((self.uploads, self._tip(self.canonical, TAG)), ([], ""))

    def test_an_unusable_mirrors_file_stops_before_the_first_change(self) -> None:
        mirrors = Path(self.repo, "MIRRORS")
        head = git(self.repo, "rev-parse", "HEAD")
        mirrors.unlink()
        mirrors.symlink_to("pyproject.toml")

        code, out = self._release("--force")

        self.assertEqual(code, 1)
        self.assertIn(str(mirrors), out)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(self._tip(self.canonical, TAG), "")

    def test_a_modified_file_stops_the_release_without_a_traceback(self) -> None:
        Path(self.repo, "CHANGELOG.md").write_text("edited\n", encoding="utf-8")

        code, out = self._release("--force")

        self.assertEqual(code, 1)
        self.assertIn("CHANGELOG.md", out)
        self.assertEqual(self._tip(self.canonical, TAG), "")

    def test_a_server_that_refuses_the_branch_gets_no_version_tag(self) -> None:
        hook = Path(self.canonical, "hooks", "update")
        hook.parent.mkdir(exist_ok=True)
        hook.write_text('#!/bin/sh\n[ "$1" != refs/heads/feat ]\n', encoding="utf-8")
        hook.chmod(0o700)

        code, out = self._release("--force")

        self.assertEqual(code, 1, out)
        self.assertEqual((self.uploads, self._tip(self.canonical, TAG)), ([], ""))

    def test_no_publish_does_not_need_the_mirrors_file(self) -> None:
        git(self.repo, "rm", "-q", "MIRRORS")
        Path(self.repo, "MIRRORS").symlink_to("pyproject.toml")
        git(self.repo, "add", "MIRRORS")
        git(self.repo, "commit", "-q", "-S", "-m", "link")

        code, out = self._release("--force", "--no-publish")

        self.assertEqual(code, 0, out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")


if __name__ == "__main__":
    unittest.main()
