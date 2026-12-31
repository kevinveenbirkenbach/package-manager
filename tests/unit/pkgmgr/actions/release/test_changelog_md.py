from __future__ import annotations

import unittest

from pkgmgr.actions.release.files.changelog_md import _insert_after_h1, newest_entry
from pkgmgr.core.version.semver import SemVer

ENTRY = "## [1.0.0] - 2026-09-18\n\nOfficial Release\n\n"
LINKS = "[1.0.0]: https://example.org/1.0.0\n[docs]: <https://example.org>\n"


class TestInsertAfterH1(unittest.TestCase):
    def _assert_lint_clean(self, document: str) -> None:
        self.assertNotIn(
            "\n\n\n",
            document,
            f"MD012: multiple consecutive blank lines in\n{document!r}",
        )
        self.assertTrue(
            document.endswith("\n") and not document.endswith("\n\n"),
            f"MD012: blank line at end of file in\n{document!r}",
        )

    def test_an_empty_changelog_gets_one_trailing_newline(self) -> None:
        self._assert_lint_clean(_insert_after_h1("", ENTRY))

    def test_a_first_entry_under_a_bare_h1_gets_one_trailing_newline(self) -> None:
        self._assert_lint_clean(_insert_after_h1("# Changelog\n", ENTRY))

    def test_a_second_entry_stays_separated_from_the_first(self) -> None:
        existing = "# Changelog\n\n## [0.9.0] - 2026-09-01\n\nOlder\n"
        document = _insert_after_h1(existing, ENTRY)
        self._assert_lint_clean(document)
        self.assertIn("Official Release\n\n## [0.9.0]", document)

    def test_a_legacy_headerless_changelog_gains_an_h1(self) -> None:
        document = _insert_after_h1("## [0.9.0] - 2026-09-01\n\nOlder\n", ENTRY)
        self._assert_lint_clean(document)
        self.assertTrue(document.startswith("# Changelog\n\n## [1.0.0]"))


class TestNewestEntry(unittest.TestCase):
    def test_the_newest_version_comes_with_its_own_text_only(self) -> None:
        first = SemVer(1, 0, 0)
        older = "## [0.9.0]\n\nOlder\n"
        for text, expected in (
            ("", None),
            ("# Changelog\n\nNo release yet.\n", None),
            (f"# Changelog\n\n## [v1.0.0]\n\n{older}", (first, "")),
            (f"# Changelog\n\n{ENTRY}{older}", (first, "Official Release")),
            (f"# Changelog\n\n{ENTRY}{LINKS}", (first, "Official Release")),
            (
                f"# Changelog\n\n## [Unreleased]\n\n- soon\n\n{ENTRY}### Notes\n\n- one\n",
                (first, "Official Release\n\n### Notes\n\n- one"),
            ),
        ):
            with self.subTest(text=text):
                self.assertEqual(newest_entry(text), expected)


if __name__ == "__main__":
    unittest.main()
