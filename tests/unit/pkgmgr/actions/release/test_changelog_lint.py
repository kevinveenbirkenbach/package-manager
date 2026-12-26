from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.release.files import changelog_lint
from pkgmgr.actions.release.files.changelog_lint import (
    ChangelogLintError,
    lint_changelog_context,
    lint_changelog_entry,
    transform_changelog_message,
)
from pkgmgr.actions.release.files.changelog_md import _insert_after_h1
from tests.support.programs import fake_programs, needs_programs

_OLD_ASTERISK_FILE = "# Changelog\n\n## [1.0.0] - 2026-01-01\n\n* old bullet\n"


class TestTransformChangelogMessage(unittest.TestCase):
    def test_heading_is_pushed_below_the_release_heading(self) -> None:
        out = transform_changelog_message("# Title\n\nbody")
        self.assertIn("### Title", out)
        self.assertNotIn("**Title**", out)

    def test_a_heading_already_deep_enough_keeps_its_level(self) -> None:
        self.assertEqual(
            transform_changelog_message("### Sub heading"), "### Sub heading"
        )

    def test_a_deeper_heading_is_left_alone(self) -> None:
        self.assertEqual(transform_changelog_message("#### Deeper"), "#### Deeper")

    def test_inline_code_becomes_italic(self) -> None:
        out = transform_changelog_message("use `pkgmgr release` now")
        self.assertEqual(out, "use *pkgmgr release* now")
        self.assertNotIn("`", out)

    def test_plain_message_is_unchanged(self) -> None:
        self.assertEqual(transform_changelog_message("just text"), "just text")

    def test_no_backtick_survives_and_no_heading_competes(self) -> None:
        out = transform_changelog_message("# Heading\n\n* item with `code`")
        self.assertNotIn("`", out)
        for line in out.split("\n"):
            if line.lstrip().startswith("#"):
                self.assertTrue(line.startswith("###"), line)


class ChangelogCase(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        self.changelog = str(self.folder / "CHANGELOG.md")


class TestLintChangelogEntry(ChangelogCase):
    def test_clean_entry_has_no_findings(self) -> None:
        entry = "## [1.0.0] - 2026-01-01\n\n- a clean bullet\n\n"
        self.assertEqual(lint_changelog_entry(self.changelog, entry), [])

    def test_a_structured_message_survives_its_own_transform(self) -> None:
        body = transform_changelog_message(
            "# Security\n\n- a bullet\n\n## Fixed\n\n- another bullet"
        )
        entry = f"## [1.0.0] - 2026-01-01\n\n{body}\n\n"
        self.assertEqual(lint_changelog_entry(self.changelog, entry), [])

    def test_the_builtin_check_refuses_a_non_dash_list_marker(self) -> None:
        entry = "## [1.0.0] - 2026-01-01\n\n* a bullet\n\n"
        with patch.object(changelog_lint.shutil, "which", return_value=None):
            findings = lint_changelog_entry(self.changelog, entry)
        self.assertTrue(any("MD004" in finding for finding in findings), findings)


class TestRulesOfTheRepository(ChangelogCase):
    def setUp(self) -> None:
        super().setUp()
        self.calls = fake_programs(
            self,
            {
                "markdownlint-cli2": "read -r rules < .markdownlint-cli2.jsonc\n"
                'echo "entry.md:3 MD013 $PWD $rules"\n'
                '[ -e node_modules/rules.json ] && echo "entry.md:4 MD999 package"\n'
                "exit 1"
            },
        )

    def _applied(self, name: str, text: str) -> tuple[Path, dict]:
        """
        Args:
            name: a file with settings of the repository.
            text: its content.

        Returns:
            The folder the linter ran in and the settings it found there.
        """
        file = self.folder / name
        file.write_text(text)
        (finding,) = lint_changelog_entry(self.changelog, "- a bullet")
        file.unlink()
        folder, settings = finding.partition("MD013 ")[2].split(" ", 1)
        return Path(folder), json.loads(settings)

    def test_only_the_rules_reach_the_linter(self) -> None:
        plugin = "customRules: [./rule.cjs]\n"
        for name, text in (
            (".markdownlint.jsonc", '{ // why\n "MD013": {"line_length": 100,},\n}'),
            (".markdownlint.json", '{"MD013": /* why */ {"line_length": 100}}'),
            (".markdownlint.yml", "MD013:\n  line_length: 100\n"),
            (
                ".markdownlint-cli2.jsonc",
                '{"config": {"MD013": {"line_length": 100}}, "customRules": ["./x"]}',
            ),
            (
                ".markdownlint-cli2.yaml",
                f"config:\n  MD013:\n    line_length: 100\n{plugin}",
            ),
        ):
            with self.subTest(name):
                folder, settings = self._applied(name, text)
                self.assertEqual(settings, {"config": {"MD013": {"line_length": 100}}})
                self.assertNotEqual(folder.resolve(), self.folder.resolve())

    def test_rules_may_extend_those_of_another_file(self) -> None:
        (self.folder / "base.json").write_text("{}")

        _, settings = self._applied(".markdownlint.yaml", "extends: base.json\n")

        base = str((self.folder / "base.json").resolve())
        self.assertEqual(settings, {"config": {"extends": base}})

    def test_rules_may_extend_a_package_of_the_repository(self) -> None:
        (self.folder / "node_modules").mkdir()
        (self.folder / "node_modules" / "rules.json").write_text("{}")
        (self.folder / ".markdownlint.yaml").write_text("extends: rules.json\n")

        *_, last = lint_changelog_entry(self.changelog, "- a bullet")

        self.assertIn("MD999", last)

    def test_rules_that_are_a_program_do_not_run(self) -> None:
        for name, beside in (
            (".markdownlint-cli2.cjs", "README.md"),
            (".markdownlint.mjs", "README.md"),
            (".markdownlint.cjs", ".markdownlint-cli2.jsonc"),
        ):
            with self.subTest(name), redirect_stdout(io.StringIO()) as out:
                (self.folder / name).write_text("process.exit(1)\n")
                (self.folder / beside).write_text('{"globs": ["*.md"]}')

                findings = lint_changelog_entry(self.changelog, "* a bullet")
                context = lint_changelog_context(self.changelog, "", "* a bullet")

                (self.folder / name).unlink()
                self.assertEqual((len(findings), context, self.calls()), (1, [], []))
                self.assertIn(name, out.getvalue())

    def test_settings_nobody_can_read_stop_the_release(self) -> None:
        for name, text in (
            (".markdownlint.json", "{"),
            (".markdownlint-cli2.yaml", "config: [\n"),
        ):
            with self.subTest(name), self.assertRaisesRegex(ChangelogLintError, name):
                self._applied(name, text)
            (self.folder / name).unlink()


@needs_programs("markdownlint-cli2")
class TestLintChangelogContext(ChangelogCase):
    def test_a_marker_that_breaks_the_files_consistency_is_reported(self) -> None:
        entry = "## [1.1.0] - 2026-02-01\n\n- new bullet\n\n"
        merged = _insert_after_h1(_OLD_ASTERISK_FILE, entry)
        findings = lint_changelog_context(self.changelog, _OLD_ASTERISK_FILE, merged)
        self.assertTrue(any("MD004" in finding for finding in findings), findings)

    def test_a_finding_the_file_already_has_is_not_blamed_on_the_entry(self) -> None:
        existing = "# Changelog\n\n## [1.0.0] - 2026-01-01\n\n* old bullet \n"
        entry = "## [1.1.0] - 2026-02-01\n\n* new bullet\n\n"
        merged = _insert_after_h1(existing, entry)
        self.assertEqual(lint_changelog_context(self.changelog, existing, merged), [])

    def test_a_consistent_entry_has_no_findings(self) -> None:
        entry = "## [1.1.0] - 2026-02-01\n\n* new bullet\n\n"
        merged = _insert_after_h1(_OLD_ASTERISK_FILE, entry)
        self.assertEqual(
            lint_changelog_context(self.changelog, _OLD_ASTERISK_FILE, merged), []
        )


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
