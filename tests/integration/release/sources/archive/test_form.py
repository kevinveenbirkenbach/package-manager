from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.release.files import changelog_md
from tests.integration.release.sources.archive._case import (
    DEBIAN,
    DEBIAN_TEXT,
    FORMED,
    HEADING,
    MOVED,
    SPEC,
    SPEC_TEXT,
    ArchiveCase,
    changelog_of,
    git,
)

UNFORMED = "Faster and smaller.\n\nFixed:\n\n- Speed"
STAGES = ((), ("--preview",), ("--prepare",))


class FormTests(ArchiveCase):
    def setUp(self) -> None:
        super().setUp()
        self.released_before(8)

    def _assert_nothing_new(self, before: tuple[str, str, str], out: str) -> None:
        self.assertEqual((self.left_behind(), self.files()), (before, []), out)
        self.assertEqual(self.changelog.read_text("utf-8"), changelog_of(8))
        self.assertEqual(self._tip(self.canonical, "refs/tags/v0.8.1"), "")

    def test_a_text_of_another_form_is_refused_before_a_change(self) -> None:
        before = self.left_behind()
        for options in STAGES:
            with self.subTest(options=options):
                code, out = self.release_with(UNFORMED, *options)

                self.assertEqual(code, 1, out)
                self.assertIn("line 3 of the text: 'Fixed:'", out)
                self.assertIn("write '\U0001f41b Fixed:'", out)
                self.assertIn("line 6 of the text: nobody is named", out)
                self._assert_nothing_new(before, out)

    def test_a_text_that_loses_its_form_in_the_changelog_is_refused(self) -> None:
        before = self.left_behind()
        text = FORMED.replace(
            "the old name\n", "the issues\n  # 12 and 13 are gone\n", 1
        )
        for options in STAGES:
            with self.subTest(options=options):
                code, out = self.release_with(text, *options)

                self.assertEqual(code, 1, out)
                self.assertIn("'### 12 and 13 are gone' is no group", out)
                self._assert_nothing_new(before, out)

    def test_a_release_without_a_text_is_refused_where_no_editor_opens(self) -> None:
        before = self.left_behind()
        for options in STAGES:
            with self.subTest(options=options):
                code, out = self.pkgmgr("release", "patch", "--force", *options)

                self.assertEqual(code, 1, out)
                self.assertIn("needs a text for each release", out)
                self._assert_nothing_new(before, out)

    def test_the_editor_opens_again_until_the_text_has_the_form(self) -> None:
        with patch.object(
            changelog_md, "_open_editor_for_changelog", side_effect=["Fix.", FORMED]
        ) as editor:
            code, out = self.pkgmgr(
                "release", "patch", "--force", "--no-publish", typed="\n"
            )

        self.assertEqual(code, 0, out)
        attempt, findings = editor.call_args_list[1].args
        self.assertEqual(attempt, "Fix.")
        self.assertIn("line 2 of the text: nobody is named", findings[0])
        tag = git(self.canonical, "tag", "-l", "--format=%(contents)", "v0.8.1")
        self.assertEqual(tag, FORMED)

    def test_an_empty_editor_releases_nothing(self) -> None:
        before = self.left_behind()
        with patch.dict(os.environ, {"EDITOR": "true"}):
            code, out = self.pkgmgr("release", "patch", "--force", typed="\n")

        self.assertEqual(code, 1, out)
        self.assertIn("needs a text for each release", out)
        self._assert_nothing_new(before, out)

    def _prepared_in_another_form(self) -> None:
        self.assertEqual(self.release("--prepare")[0], 0)
        text = self.changelog.read_text(encoding="utf-8")
        self.changelog.write_text(
            text.replace("\U0001f465 Contributors:", "Contributors:"), encoding="utf-8"
        )

    def test_finish_gives_no_tag_to_an_entry_of_another_form(self) -> None:
        self._prepared_in_another_form()
        git(self.repo, "add", "CHANGELOG.md")
        self.commit()
        self.merge()

        for options in ((), ("--preview",)):
            with self.subTest(options=options):
                code, out = self.finish("--no-publish", *options)

                self.assertEqual(code, 1, out)
                self.assertIn("line 11 of the text: 'Contributors:'", out)
                self.assertIn("through a pull request", out)
                self.assertEqual(self._tip(self.canonical, "refs/tags/v0.8.1"), "")

    def test_finish_names_a_wrong_version_and_a_wrong_form_together(self) -> None:
        self._prepared_in_another_form()
        project = Path(self.repo, "pyproject.toml")
        prepared = project.read_text(encoding="utf-8")
        project.write_text(prepared.replace("0.8.1", "0.7.9"), encoding="utf-8")
        git(self.repo, "add", "CHANGELOG.md", "pyproject.toml")
        self.commit()
        self.merge()

        code, out = self.finish("--no-publish")

        self.assertEqual(code, 1, out)
        self.assertIn("pyproject.toml 0.7.9", out)
        self.assertIn("line 11 of the text: 'Contributors:'", out)
        self.assertEqual(self._tip(self.canonical, "refs/tags/v0.8.1"), "")


class NoFolderTests(ArchiveCase):
    def _newest_versions(self) -> list[str]:
        return HEADING.findall(self.changelog.read_text(encoding="utf-8"))[:3]

    def test_without_the_folder_any_text_and_none_are_released(self) -> None:
        self.released_without_folder(8)

        self.assertEqual(self.release_with(UNFORMED)[0], 0)
        code, out = self.pkgmgr("release", "patch", "--force", "--no-publish")

        self.assertEqual(code, 0, out)
        self.assertEqual(self._newest_versions(), ["0.8.2", "0.8.1", "0.8.0"])


class FourPlacesTests(ArchiveCase):
    def _stanza(self, path: str, start: str, end: str, indent: str) -> str:
        """
        Args:
            path: a changelog of a package.
            start: how the line above the text of the newest release starts.
            end: how the line below it starts.
            indent: what stands in front of each line of the text.

        Returns:
            That text, without what the package adds.
        """
        lines = Path(self.repo, path).read_text(encoding="utf-8").split("\n")
        first = next(n for n, line in enumerate(lines) if line.startswith(start))
        last = next(n for n, line in enumerate(lines) if n > first and line[:4] == end)
        text = lines[first + 1 : last]
        for line in filter(None, text):
            self.assertTrue(line.startswith(indent), line)
        return "\n".join(line.removeprefix(indent) for line in text).strip("\n")

    def test_the_same_text_stands_in_all_four_places(self) -> None:
        self.released_before(8)
        self.write({DEBIAN: DEBIAN_TEXT, SPEC: SPEC_TEXT})

        self.released()

        text = self.changelog.read_text(encoding="utf-8")
        entry = text.partition("## [0.8.1]")[2].partition("\n\n")[2]
        self.assertEqual(entry.partition("\n\n## ")[0], FORMED)
        tag = git(self.canonical, "tag", "-l", "--format=%(contents)", "v0.8.1")
        self.assertEqual(tag, FORMED)
        debian = self._stanza(DEBIAN, "proj (0.8.1", " -- ", "  ")
        self.assertEqual(debian, FORMED)
        rpm = self._stanza(SPEC, "* ", "* Th", "- ")
        self.assertEqual(rpm, FORMED)
        self.assertEqual(self.files(), MOVED)


if __name__ == "__main__":
    unittest.main()
