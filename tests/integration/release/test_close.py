from __future__ import annotations

import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.publish import PublishError
from tests.integration.release._case import TAG, ReleaseCase, git


class ReleaseCloseTests(ReleaseCase):
    def _release(self, *options: str, typed: str | None = None) -> tuple[int, str]:
        return self.pkgmgr("release", "patch", "-m", "Fix", *options, typed=typed)

    def _assert_closed(self) -> None:
        self.assertEqual(self.branch(), "main")
        self.assertEqual(git(self.repo, "branch", "--list", "feat"), "")
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), "")
        git(self.canonical, "merge-base", "--is-ancestor", TAG, "refs/heads/main")

    def _assert_only_released(self) -> None:
        self.assertNotEqual(self._tip(self.canonical, TAG), "")
        self.assertEqual(self.uploads, ["feat"])
        self.assertEqual(self.branch(), "feat")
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
            "pkgmgr.actions.release.closing.close_branch_at",
            side_effect=RuntimeError("origin has other commits"),
        ):
            code, out = self._release("--close", "--force")

        self.assertEqual(code, 1)
        self.assertIn("release is done", out)
        self.assertIn("origin has other commits", out)
        self.assertIn(f"'pkgmgr branch close feat' in {self.repo} goes on", out)
        self._assert_only_released()

    def _doing(self, *command: str) -> Callable[..., None]:
        def upload(*_args: object) -> None:
            git(self.repo, *command)

        return upload

    def test_unfinished_work_is_not_closed_with_the_branch(self) -> None:
        for theirs in (
            ("switch", "-q", "-c", "elsewhere"),
            ("commit", "-q", "--allow-empty", "-m", "unfinished"),
        ):
            with (
                self.subTest(theirs=theirs),
                patch(
                    "pkgmgr.actions.publish.workflow._upload",
                    side_effect=self._doing(*theirs),
                ),
            ):
                code, out = self._release("--close", "--force")

                self.assertEqual(code, 1, out)
                self.assertIn("release is done", out)
                self.assertIn(f"'pkgmgr branch close feat' in {self.repo}", out)
                self.assertEqual(self._tip(self.canonical), self.init)
                self.assertNotEqual(self._tip(self.canonical, "refs/heads/feat"), "")
                git(self.repo, "switch", "-q", "feat")

    def test_a_failed_upload_keeps_the_release_and_the_branch(self) -> None:
        with patch(
            "pkgmgr.actions.publish.workflow._upload",
            side_effect=PublishError("no network"),
        ):
            code, out = self._release("--close", "--force")

        self.assertEqual(code, 1, out)
        for part in ("release is done", "branch stays", "no network"):
            self.assertIn(part, out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")
        self.assertEqual(self.branch(), "feat")
        self.assertEqual(self._tip(self.canonical), self.init)

        self._assert_printed_retry_goes_on(out)

    def _assert_printed_retry_goes_on(self, out: str) -> None:
        printed = out.partition("'pkgmgr release --retry")[2].partition("'")[0]

        code, out = self.pkgmgr("release", "--retry", *printed.split())

        self.assertEqual((code, self.uploads), (0, ["feat"]), out)
        self._assert_closed()

    def test_a_retry_closes_the_branch_that_a_refused_push_kept(self) -> None:
        hook = self.refuse("refs/heads/feat", self.canonical)

        code, out = self._release("--close", "--force")

        self.assertEqual((code, self._tip(self.canonical, TAG)), (1, ""), out)
        hook.unlink()

        self._assert_printed_retry_goes_on(out)

    def test_a_retry_asks_before_it_closes(self) -> None:
        self.assertEqual(self._release("--force")[0], 0)

        code, out = self.pkgmgr("release", "--retry", "--close", "--preview")

        self.assertEqual(code, 0, out)
        self.assertIn("Would ask at the end", out)

        code, out = self.pkgmgr("release", "--retry", "--close", typed="n\n")

        self.assertEqual((code, self.branch()), (1, "feat"), out)
        self.assertIn("'pkgmgr branch close feat'", out)

    def test_a_retry_repeats_that_nothing_is_published(self) -> None:
        hook = self.refuse("refs/heads/feat", self.canonical)

        code, out = self._release("--force", "--no-publish")

        self.assertEqual(code, 1, out)
        self.assertIn(f"'pkgmgr release --retry --no-publish' in {self.repo}", out)
        hook.unlink()

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual((code, self.uploads), (0, []), out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")

    def test_an_interrupted_upload_or_closing_names_the_way_on(self) -> None:
        for step, named in (
            ("publish.workflow._upload", "release --retry --close --force"),
            ("release.closing.close_branch_at", "branch close feat"),
        ):
            with self.subTest(step=step):
                with patch(f"pkgmgr.actions.{step}", side_effect=KeyboardInterrupt):
                    code, out = self._release("--close", "--force")

                self.assertEqual(code, 130, out)
                self.assertIn("The release is done", out)
                self.assertRegex(out, f"'pkgmgr {named}[^']*' in {self.repo}")

    def test_a_no_to_the_release_changes_nothing(self) -> None:
        head = git(self.repo, "rev-parse", "HEAD")

        self.assertEqual(self._release("--close", typed="n\n")[0], 1)

        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual((self.uploads, self._tip(self.canonical, TAG)), ([], ""))

    def test_a_preview_names_the_question_and_keeps_the_branch(self) -> None:
        code, out = self._release("--close", "--preview")

        self.assertEqual(code, 0)
        self.assertIn("Would ask", out)
        self.assertEqual(self.branch(), "feat")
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
        self.refuse("refs/heads/feat", self.canonical)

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
