from __future__ import annotations

import contextlib
import io
import os
import tempfile
import unittest
from pathlib import Path

from pkgmgr.actions.changelog.entries import (
    ChangelogArchiveError,
    archived,
    split,
    version_in,
)
from pkgmgr.actions.changelog.older import move_older
from pkgmgr.actions.release.files.changelog_md import RELEASE_RE
from pkgmgr.actions.release.files.textfile import write_text


def entry_of(heading: str) -> str:
    return f"{heading}\n\n- Change\n\n"


def release(version: str) -> str:
    return entry_of(f"## [{version}] - 2026-01-02")


def moved(changelog: str) -> str:
    with contextlib.redirect_stdout(io.StringIO()):
        return move_older("CHANGELOG.md", changelog, False, write_text)


SEVEN = "".join(release(f"2.{n}.0") for n in range(7, 0, -1))


class MoveOlderTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(folder.name)
        self.folder = Path("docs", "changelog")
        self.folder.mkdir(parents=True)

    def _move(self, *older: str) -> str:
        return self._move_below("# Changelog\n\n", *older)

    def _move_below(self, head: str, *older: str) -> str:
        """
        Args:
            head: what stands above the releases.
            older: the releases below the seven newest.

        Returns:
            The new text of the changelog.
        """
        return moved(head + SEVEN + "".join(older))

    def _files(self) -> dict[str, str]:
        return {path.name: path.read_text("utf-8") for path in self.folder.iterdir()}

    def _refused(self, *older: str) -> str:
        before = self._files()
        with self.assertRaises(ChangelogArchiveError) as raised:
            self._move(*older)
        self.assertEqual(self._files(), before)
        return str(raised.exception)

    def test_each_older_release_gets_the_file_core_would_give_it(self) -> None:
        text = self._move(release("1.10.0"), release("1.2.3"))

        pages = {
            f"{padded}-2026-01-02.md": f"# {version} (2026-01-02)\n\n"
            f"{release(version).rstrip()}\n"
            for padded, version in (("001.010.000", "1.10.0"), ("001.002.003", "1.2.3"))
        }
        self.assertEqual(self._files(), pages)
        links = "".join(f"- [{name}](docs/changelog/{name})\n" for name in pages)
        self.assertEqual(
            text, f"# Changelog\n\n{SEVEN.rstrip()}\n\n## Older Releases\n\n{links}"
        )

    def test_a_second_run_changes_nothing(self) -> None:
        text = self._move(release("1.0.0"))

        self.assertEqual(moved(text), text)

    def test_seven_releases_and_no_file_leave_the_text_alone(self) -> None:
        text = "# Changelog\n\n" + SEVEN + "\n\n"

        self.assertEqual(moved(text), text)

    def test_the_list_is_written_anew_wherever_and_however_it_stood(self) -> None:
        (self.folder / "000.009.000-2026-01-02.md").write_text("x", encoding="utf-8")
        item = "[old](docs/changelog/000.009.000-2026-01-02.md)"
        for title in ("## Older Releases", "## Archive", "## older releases"):
            for bullet in "*-":
                stood = f"{title}\n\n{bullet} {item}\n{bullet} {item}\n\n"
                with self.subTest(stood=stood):
                    text = self._move(stood, release("1.0.0"))

                    self.assertEqual(text.count("Releases"), 1)
                    self.assertNotIn("Archive", text)
                    self.assertEqual(text.count("(docs/changelog/000.009.000-"), 1)
                    self.assertTrue(text.endswith("000.009.000-2026-01-02.md)\n"))

    def test_a_list_without_files_goes_away(self) -> None:
        item = "- [x](docs/changelog/000.001.000-2026-01-02.md)"

        text = self._move(f"## Older Releases\n\n{item}\n")

        self.assertEqual(text, f"# Changelog\n\n{SEVEN.rstrip()}\n")

    def test_a_line_the_new_list_would_lose_is_refused(self) -> None:
        item = "- [x](docs/changelog/001.000.000-2026-01-02.md)"
        for line in (
            f"{item}: the big one",
            "### 2026",
            "- [1.x and before](docs/changelog/v1.md)",
        ):
            with self.subTest(line=line):
                said = self._refused(f"## Older Releases\n\n{line}\n{item}\n")

                self.assertIn(f"'{line}' stands in the list of older releases", said)

    def test_a_section_that_would_move_with_a_release_is_refused(self) -> None:
        for section, shown in (
            ("## License", "## License"),
            ("# [1.8.0](https://example.org) (2026-01-02)", "# [1.8.0]("),
            ("Before 1.0\n==========", "Before 1.0"),
            ("## [Unreleased]", "## [Unreleased]"),
            ("## 0.3.0 (2025-03-01)", "## 0.3.0 (2025-03-01)"),
            ("## Archive\n\n- [wiki](https://example.org)", "## Archive"),
            ("## [0.1.0-\x1b[31mred] - 2025-01-02", "## [0.1.0-\\x1b[31mred] - 2025"),
        ):
            with self.subTest(section=section):
                said = self._refused(release("1.0.0"), entry_of(section))

                self.assertIn(f"'{shown}", said)
                self.assertIn("would move with the release 1.0.0 above it", said)

    def test_a_release_in_a_code_block_is_refused(self) -> None:
        other = release("0.9.0")
        for block in (
            f"```text\n{other}```\n",
            f"- a point\n\n  ```sh\n  make\n\n{other}",
            f"~~~\n{other}",
            f"~~~md\n## Older Releases\n\n~~~\n\n{other}",
        ):
            with self.subTest(block=block):
                said = self._refused(release("1.0.0") + block)

                self.assertRegex(said, r"'## (\[0\.9|Older).* stands in a code block")

    def test_a_code_block_moves_with_its_release(self) -> None:
        for block in (
            "- ```sh\n  # make\n  ```\n",
            "- ```sh\n# make\n```\n",
            "````\n# one\n```\n## two\n`````\n",
            "```make``` is a word\n",
        ):
            with self.subTest(block=block):
                plain = "```\nmake\n```\n"

                self._move(release("1.0.0") + block + release("0.9.0") + plain)

                older, newer = (self._files()[name] for name in sorted(self._files()))
                self.assertTrue(newer.endswith(block))
                [moved_too] = split(older)[1]
                self.assertEqual(moved_too.version, "0.9.0")
                self.assertTrue(older.endswith(plain))
                for path in self.folder.iterdir():
                    path.unlink()

    def test_the_addresses_of_links_stay_and_go_along_with_their_release(self) -> None:
        newest, oldest = (f"[{v}]: https://example.org/{v}" for v in ("2.7.0", "1.0.0"))

        text = self._move(release("1.0.0"), f"{newest}\n{oldest}\n")

        self.assertTrue(text.endswith(f".md)\n\n{newest}\n{oldest}\n"))
        page = self._files()["001.000.000-2026-01-02.md"]
        self.assertEqual(page.split("\n")[-3:], ["", oldest, ""])
        self.assertNotIn(newest, page)
        self.assertEqual(moved(text), text)

    def test_what_stands_above_the_first_release_stays(self) -> None:
        head = "# Changelog\n\nWords.\n\n## [Unreleased]\n\n- Soon\n\n"

        self.assertTrue(self._move_below(head, release("1.0.0")).startswith(head))

    def test_only_the_missing_page_is_written(self) -> None:
        page = "# 1.0.0 (2026-01-02)\n\n## [1.0.0] - 2026-01-02\n\n- Change\n"
        file = self.folder / "001.000.000-2026-01-02.md"
        file.write_text(page, encoding="utf-8")
        before = file.stat().st_ino

        text = self._move(release("1.0.0"))

        self.assertEqual((self._files()[file.name], file.stat().st_ino), (page, before))
        self.assertNotIn("## [1.0.0]", text)

    def test_a_release_that_would_get_lost_or_doubled_is_refused(self) -> None:
        self.assertIn("names one version twice", self._refused(*[release("1.0.0")] * 2))
        self.assertIn("names no date", self._refused(entry_of("## [1.0.0]")))
        for version, name in (
            ("1.0.0", "001.000.000-2026-01-02.md"),
            ("1.0.0", "001.000.000-2026-01-03.md"),
            ("2.7.0", "002.007.000-2026-01-02.md"),
        ):
            with self.subTest(name=name):
                (self.folder / name).write_text("mine", encoding="utf-8")

                said = self._refused(release("1.0.0"))

                self.assertIn(f"Version {version} stands in CHANGELOG.md and", said)
                (self.folder / name).unlink()

    def test_an_address_that_others_need_does_not_move(self) -> None:
        address = "  [The Docs]: https://example.org/docs 'All of them'"
        user = "## [2.0.0] - 2026-01-02\n\n- See [it][the docs]\n\n"

        said = self._refused(user, release("1.0.0") + f"{address}\n\n<!-- end -->\n")

        self.assertIn(f"'{address}' in CHANGELOG.md would move", said)
        self.assertIn("Put it at the end of the file", said)

    def test_an_address_goes_along_whatever_its_case(self) -> None:
        self._move(
            entry_of("## [1.0.0] - 2026-01-02\n\n[The Docs]"), "[the docs]: /x\n"
        )

        [page] = self._files().values()
        self.assertTrue(page.endswith("\n\n[the docs]: /x\n"))

    def test_a_last_line_that_is_no_address_moves(self) -> None:
        line = "[BREAKING]: the option foo is gone"

        text = self._move(release("1.0.0") + f"{line}\n")

        [page] = self._files().values()
        self.assertTrue(page.endswith(f"{line}\n"))
        self.assertNotIn(line, text)

    def test_many_open_code_blocks_take_no_long_time(self) -> None:
        marks = f"{'`' * 50}\n" * 4001

        self.assertIn("stands in a code block", self._refused(marks, release("1.0.0")))

    def test_two_files_of_one_version_are_refused(self) -> None:
        names = [f"001.000.000-2026-01-0{day}.md" for day in (3, 2)]
        for name in names:
            (self.folder / name).write_text("mine", encoding="utf-8")

        said = self._refused()

        self.assertIn(
            f"docs/changelog names one version twice: {', '.join(names)}", said
        )

    def test_a_heading_cannot_lead_out_of_the_folder(self) -> None:
        said = self._refused(release("1.0.0"), release("1.0.0-../../../x"))

        self.assertIn("'## [1.0.0-../../../x] - 2026-01-02' in CHANGELOG.md", said)


class NameTests(unittest.TestCase):
    def test_only_a_version_with_a_date_counts(self) -> None:
        there = [
            "001.000.000-2026-01-01.md",
            "010.000.000-2026-01-01.md",
            "002.000.000-rc.1-2026-01-01.md",
            "002.000.000-2026-01-01.md",
            "2026.001.000-2026-01-01.md",
        ]
        others = ["README.md", "details", "1.0.0.md", "001.000.000.md", "x.txt"]

        self.assertEqual(
            archived([*others, *there]), [there[i] for i in (4, 1, 3, 2, 0)]
        )

    def test_a_name_gives_back_its_version(self) -> None:
        for version in ("0.0.1", "10.200.3", "2026.1.0", "1.0.0-rc.1", "1.0.0+a-b"):
            with self.subTest(version=version):
                _, [entry], _ = split(release(version))

                self.assertEqual(entry.version, version)
                self.assertEqual(version_in(entry.file_name()), version)
                self.assertEqual(archived([entry.file_name()]), [entry.file_name()])

    def test_a_moved_page_still_names_its_release_to_every_reader(self) -> None:
        _, [entry], _ = split(entry_of("## [v1.2.3] - 2026-01-02 [YANKED]"))

        self.assertEqual(entry.file_name(), "001.002.003-2026-01-02.md")
        self.assertEqual(RELEASE_RE.search(entry.page())[1], "v1.2.3")


if __name__ == "__main__":
    unittest.main()
