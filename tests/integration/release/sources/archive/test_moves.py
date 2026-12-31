from __future__ import annotations

import datetime
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from tests.integration.release.sources.archive._case import (
    DATED_DETAILS,
    DETAILS,
    LISTED,
    MOVED,
    ArchiveCase,
    changelog_of,
    entry,
    git,
)


class MoveTests(ArchiveCase):
    def test_the_release_commit_moves_what_lies_beyond_the_seventh(self) -> None:
        self.released_before(8)

        self.released()

        moved = ["000.001.000-2025-01-02.md", "000.002.000-2025-01-03.md"]
        self.assertEqual(self.files(), moved)
        self.assertEqual(
            sorted(self.released_files()),
            ["CHANGELOG.md", *(f"docs/changelog/{n}" for n in moved), "pyproject.toml"],
        )
        page = Path(self.folder, moved[0]).read_text(encoding="utf-8")
        self.assertEqual(page, f"# 0.1.0 (2025-01-02)\n\n{entry(1).rstrip()}\n")
        self.assert_each_stands_once(8, "0.8.1")
        self.assert_list_fits()
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(
            self._tip(self.canonical, "refs/tags/v0.8.1^{commit}"),
            git(self.repo, "rev-parse", "HEAD"),
        )

    def test_the_seventh_release_moves_none(self) -> None:
        self.released_before(6)

        self.released()

        self.assertEqual(self.files(), [])
        self.assertNotIn("Older Releases", self.changelog.read_text(encoding="utf-8"))
        self.assert_each_stands_once(6, "0.6.1")

    def test_the_first_run_moves_all_at_once_and_each_later_run_one(self) -> None:
        self.released_before(33)

        self.released()

        self.assertEqual(len(self.files()), 27)
        self.assert_each_stands_once(33, "0.33.1")
        self.assert_list_fits()

        self.released()

        self.assertEqual(len(self.files()), 28)
        self.assert_each_stands_once(33, "0.33.1", "0.33.2")
        self.assert_list_fits()

    def test_a_page_with_details_is_no_archived_release(self) -> None:
        self.released_before(8)

        self.released()

        self.assertEqual(self.files(), MOVED)
        for page in (DETAILS, DATED_DETAILS):
            text = Path(self.repo, page).read_text(encoding="utf-8")
            self.assertEqual(text, "# Every point of 0.1.0\n")
        listed = LISTED.findall(self.changelog.read_text(encoding="utf-8"))
        self.assertEqual(listed, sorted(self.files(), reverse=True))

    def test_a_preview_names_the_files_and_writes_none(self) -> None:
        self.released_before(8)
        before = self.left_behind()

        out = self.released("--preview")

        self.assertIn("Would move 2 older release(s) to docs/changelog", out)
        self.assertIn("000.001.000-2025-01-02.md", out)
        [added] = (line for line in out.split("\n") if " git add " in line)
        self.assertIn("docs/changelog/000.001.000-2025-01-02.md", added)
        self.assertEqual((self.left_behind(), self.files()), (before, []))

    def test_without_the_folder_only_the_entry_is_new(self) -> None:
        self.released_without_folder(9)
        today = datetime.datetime.now().astimezone().date().isoformat()

        code, out = self.release_with("Fix")

        self.assertEqual(code, 0, out)
        self.assertFalse(self.folder.exists())
        old = changelog_of(9).removeprefix("# Changelog\n\n")
        self.assertEqual(
            self.changelog.read_bytes().decode(),
            f"# Changelog\n\n## [0.9.1] - {today}\n\nFix\n\n{old}",
        )
        self.assertEqual(self.released_files(), ["CHANGELOG.md", "pyproject.toml"])


class RefusedMoveTests(ArchiveCase):
    def _refused(self, *said: str) -> None:
        before = self.left_behind(), self.changelog.read_bytes(), self.files()
        for options in ((), ("--preview",), ("--prepare",)):
            with self.subTest(options=options):
                code, out = self.release(*options)

                self.assertEqual(code, 1, out)
                for words in said:
                    self.assertIn(words, out)
                after = self.left_behind(), self.changelog.read_bytes(), self.files()
                self.assertEqual(after, before)

    def test_a_release_that_would_stand_there_twice_stops(self) -> None:
        self.released_before(8)
        name = "docs/changelog/000.001.000-2025-01-02.md"
        self.write({name: "# 0.1.0 (2025-01-02)\n\nAnother text\n"})

        self._refused("Version 0.1.0 stands in CHANGELOG.md and in", name)

        page = f"# 0.1.0 (2025-01-02)\n\n{entry(1).rstrip()}\n"
        self.write({name: page})
        self.released()
        self.assert_each_stands_once(8, "0.8.1")
        self.assert_list_fits()

    def test_an_ignored_file_stops_the_release(self) -> None:
        self.released_before(8)
        self.write({".gitignore": "000.*\n"})

        self._refused(".gitignore keeps them out", "000.001.000-2025-01-02.md")

    def test_a_file_the_system_ignores_takes_the_release_back(self) -> None:
        self.released_before(8)
        rules = Path(self.repo).with_name("ignored")
        rules.write_text("0*.md\n", encoding="utf-8")
        system = Path(self.repo).with_name("gitconfig")
        system.write_text(f"[core]\n\texcludesFile = {rules}\n", encoding="utf-8")
        before = self.left_behind(), self.files()

        with patch.dict(
            os.environ, GIT_CONFIG_NOSYSTEM="0", GIT_CONFIG_SYSTEM=str(system)
        ):
            code, out = self.release()

        self.assertEqual(code, 1, out)
        self.assertIn("git ignores these files", out)
        self.assertEqual((self.left_behind(), self.files()), before)
        self.assertEqual(self.changelog.read_text("utf-8"), changelog_of(8))

    def test_a_file_that_git_does_not_know_stops_the_release(self) -> None:
        self.released_before(8)
        stray = self.folder / "000.000.001-2024-12-31.md"
        stray.write_text("# 0.0.1\n", encoding="utf-8")

        self._refused("holds releases that git does not know", stray.name)

    def test_a_deleted_file_stops_the_release(self) -> None:
        self.released_before(8)
        self.released()
        Path(self.folder, "000.001.000-2025-01-02.md").unlink()
        head = git(self.repo, "rev-parse", "HEAD")

        for options, reason in (
            ((), "Tracked changes in the release checkout"),
            (("--prepare",), "git has, but which are deleted here"),
        ):
            with self.subTest(options=options):
                code, out = self.release(*options)

                self.assertEqual(code, 1, out)
                self.assertIn(reason, out)
                self.assertIn("000.001.000-2025-01-02.md", out)
                self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)

    def test_a_folder_behind_a_link_stops_the_release(self) -> None:
        self.released_without_folder(8)
        Path(self.repo, "history").mkdir()
        Path(self.repo, "docs").mkdir()
        self.folder.symlink_to("../history")
        self.write({"history/README.md": "# Older releases\n"})

        self._refused("A symbolic link leads to docs/changelog")

    def test_a_release_without_a_date_stops(self) -> None:
        self.released_before(8)
        text = changelog_of(8).replace("## [0.1.0] - 2025-01-02", "## [0.1.0]")
        self.write({"CHANGELOG.md": text})

        self._refused("'## [0.1.0]' in CHANGELOG.md names no date", "YYYY-MM-DD")


if __name__ == "__main__":
    unittest.main()
