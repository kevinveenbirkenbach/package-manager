from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.git import GitRunError
from pkgmgr.core.version.source import read_changelog_version
from tests.integration.release.sources.archive._case import (
    FORMED,
    MOVED,
    ArchiveCase,
    changelog_of,
    entry,
    git,
)
from tests.support.programs import needs_normal_user

TAG = "refs/tags/v0.8.1"


class FoundAgainTests(ArchiveCase):
    def setUp(self) -> None:
        super().setUp()
        self.released_before(8)

    def _prepared_and_merged(self) -> str:
        code, out = self.release("--prepare")
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.files()), 2)
        self.assertNotIn("??", git(self.repo, "status", "--porcelain"))
        self.commit()
        return self.merge()

    def _text_of_tag(self) -> str:
        return git(self.canonical, "for-each-ref", "--format=%(contents)", TAG)

    def test_a_prepared_release_brings_the_files_and_is_finished(self) -> None:
        merged = self._prepared_and_merged()

        code, out = self.finish("--no-publish")

        self.assertEqual(code, 0, out)
        self.assertEqual(self._tip(self.canonical, f"{TAG}^{{commit}}"), merged)
        self.assertEqual(self._text_of_tag(), FORMED)
        self.assert_each_stands_once(8, "0.8.1")
        self.assert_list_fits()

    def test_the_tested_tip_of_a_merged_branch_gets_the_tag(self) -> None:
        self.assertEqual(self.release("--prepare")[0], 0)
        self.commit()
        tested, tree = git(self.repo, "rev-parse", "HEAD", "HEAD^{tree}").split()
        git(self.repo, "switch", "-q", "main")
        Path(self.repo, "other.txt").write_text("other", encoding="utf-8")
        git(self.repo, "add", "other.txt")
        self.commit()
        git(self.repo, "merge", "-q", "--no-ff", "-S", "-m", "Merge release", "feat")
        git(self.canonical, "fetch", "-q", self.repo, "main:main")

        code, out = self.finish("--no-publish", "--expect-tree", tree)

        self.assertEqual(code, 0, out)
        self.assertEqual(self._tip(self.canonical, f"{TAG}^{{commit}}"), tested)
        self.assertEqual(self.files(), MOVED)

    def test_finish_goes_on_with_a_tag_the_server_has(self) -> None:
        merged = self._prepared_and_merged()
        hook = self.refuse("refs/tags/latest", self.canonical)
        self.assertEqual(self.finish("--no-publish")[0], 0)
        hook.unlink()

        code, out = self.finish("--no-publish")

        self.assertEqual(code, 0, out)
        self.assertIn("v0.8.1 is tagged already", out)
        self.assertEqual(self._tip(self.canonical, "refs/tags/latest^{}"), merged)

    def test_finish_names_a_moved_release_that_waits_for_its_tag_too(self) -> None:
        self._prepared_and_merged()
        git(self.canonical, "tag", "-d", "v0.8.0")

        code, out = self.finish("--no-publish")

        self.assertEqual((code, self._tip(self.canonical, TAG)), (1, ""), out)
        for number in range(1, 9):
            self.assertIn(f"0.{number}.0", out.partition("names the versions")[2])

    def test_a_second_prepare_is_refused_as_before(self) -> None:
        self.assertEqual(self.release("--prepare")[0], 0)
        before = self.changelog.read_bytes()

        code, out = self.release("--prepare")

        self.assertEqual((code, self.changelog.read_bytes()), (1, before))
        self.assertEqual(self.files(), MOVED)
        self.assertIn("names version 0.8.1, which is not released yet", out)

    def test_retry_sends_the_release_with_its_files(self) -> None:
        hook = self.refuse("refs/heads/feat", self.canonical)
        code, out = self.release()
        self.assertEqual((code, self._tip(self.canonical, TAG)), (1, ""), out)
        head = git(self.repo, "rev-parse", "HEAD")
        hook.unlink()

        code, out = self.pkgmgr("release", "--retry", "--no-publish")

        self.assertEqual(code, 0, out)
        self.assertEqual(self._tip(self.canonical, "refs/heads/feat"), head)
        self.assertEqual(self._tip(self.canonical, f"{TAG}^{{commit}}"), head)
        listed = git(self.canonical, "ls-tree", "--name-only", TAG, "docs/changelog/")
        for name in MOVED:
            self.assertIn(name, listed)
        self.assert_each_stands_once(8, "0.8.1")

    def test_publish_takes_the_tag_of_a_release_with_an_archive(self) -> None:
        self.released()
        git(self.repo, "switch", "-q", "--detach", "v0.8.1")

        code, out = self.pkgmgr("publish")

        self.assertEqual((code, self.uploads), (0, ["HEAD"]), out)
        self.assertEqual(self.files(), MOVED)

    def test_the_version_of_the_changelog_is_the_newest_one(self) -> None:
        self.released()

        self.assertEqual(self.files(), MOVED)
        self.assertEqual(read_changelog_version(self.repo), "0.8.1")
        code, out = self.pkgmgr("version")
        self.assertEqual(code, 0, out)
        self.assertIn("0.8.1", out)


class TakenBackTests(ArchiveCase):
    def setUp(self) -> None:
        super().setUp()
        self.released_before(8)

    def _assert_all_is_back(self, before: tuple[str, str, str], out: str) -> None:
        self.assertEqual(self.left_behind(), before, out)
        self.assertIn("Nothing of this release is left here.", out)
        self.assertEqual(self.changelog.read_text("utf-8"), changelog_of(8))
        self.assertEqual(self.files(), [])

    def test_a_failed_release_takes_the_files_back(self) -> None:
        before = self.left_behind()
        refusals = {
            "signature": lambda: self.signs_with("exit 1"),
            "commit": lambda: self.hook("pre-commit", "exit 1"),
        }
        for step, refuse in refusals.items():
            with self.subTest(step=step):
                refuse()

                code, out = self.release()

                self.assertEqual(code, 1, out)
                self._assert_all_is_back(before, out)
        Path(self.repo, ".git", "hooks", "pre-commit").unlink()
        git(self.repo, "config", "--global", "--unset", "gpg.ssh.program")

        code, out = self.go_on(out)

        self.assertEqual(code, 0, out)
        self.assert_each_stands_once(8, "0.8.1")
        self.assert_list_fits()

    @needs_normal_user
    def test_a_folder_that_cannot_be_written_takes_the_files_back(self) -> None:
        before = self.left_behind()
        self.folder.chmod(0o500)
        self.addCleanup(self.folder.chmod, 0o700)

        code, out = self.release()

        self.assertEqual(code, 1, out)
        self._assert_all_is_back(before, out)

    def test_a_failed_prepare_takes_the_files_back(self) -> None:
        before = self.left_behind()
        written: list[str] = []

        def refuse(_files: list[str], **_options: bool) -> None:
            written.extend(self.files())
            raise GitRunError("another git process locks the index")

        with patch("pkgmgr.actions.release.undo.snapshot.add", refuse):
            code, out = self.release("--prepare")

        self.assertEqual((code, len(written)), (1, 2), out)
        self._assert_all_is_back(before, out)

    def test_work_of_somebody_else_in_the_folder_stays(self) -> None:
        readme = Path(self.folder, "README.md")
        steps: list[str] = []

        def edited(*_args: str, **_options: bool) -> None:
            steps.extend(self.files())
            if steps:
                readme.write_text("mine", encoding="utf-8")
                raise OSError(28, "No space left on device")

        target = "pkgmgr.actions.release.workflow.update_flake_version"
        with patch(target, edited):
            code, out = self.release()

        self.assertEqual((code, len(steps)), (1, 2), out)
        self.assertEqual(self.files(), [])
        self.assertEqual(self.changelog.read_text("utf-8"), changelog_of(8))
        self.assertEqual(readme.read_text(encoding="utf-8"), "mine")

    def test_the_text_of_a_moved_release_stays_as_it_was(self) -> None:
        odd = entry(1).rstrip() + "\n\n  - deeper  \n\n```text\ncode\n```\n"
        text = changelog_of(8).replace(entry(1), odd)
        self.write({"CHANGELOG.md": text})

        self.released()

        page = Path(self.folder, "000.001.000-2025-01-02.md").read_text("utf-8")
        self.assertEqual(page, f"# 0.1.0 (2025-01-02)\n\n{odd}")


if __name__ == "__main__":
    unittest.main()
