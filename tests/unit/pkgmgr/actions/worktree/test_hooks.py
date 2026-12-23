from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.worktree import hooks


class TestHookCommand(unittest.TestCase):
    def _command(self, argv: list[str]) -> list[str]:
        return hooks.hook_command(hooks.INIT_HOOK, argv, "/worktree", 3)

    def test_bare_pin_runs_the_path_root_resolved_returned(self) -> None:
        with (
            patch.object(hooks, "trusted_path", return_value="/usr/bin"),
            patch.object(hooks.shutil, "which", return_value="/usr/bin/sh"),
            patch.object(hooks, "root_resolved", return_value="/usr/bin/dash"),
        ):
            self.assertEqual(
                self._command(["sh", "{path}", "{slot}"]),
                ["/usr/bin/dash", "/worktree", "3"],
            )

    def test_bare_pin_to_a_file_not_root_controlled_is_refused(self) -> None:
        with (
            patch.object(hooks, "trusted_path", return_value="/usr/bin"),
            patch.object(hooks.shutil, "which", return_value="/usr/bin/sh"),
            patch.object(hooks, "root_resolved", return_value=None),
            self.assertRaises(RuntimeError),
        ):
            self._command(["sh"])

    def test_relative_pin_with_a_slash_is_refused(self) -> None:
        with self.assertRaises(RuntimeError):
            self._command(["./init.sh"])

    def test_empty_pin_is_refused(self) -> None:
        with self.assertRaises(RuntimeError):
            self._command([])

    def test_absolute_pin_is_kept_verbatim(self) -> None:
        self.assertEqual(self._command(["/usr/bin/sh"]), ["/usr/bin/sh"])


class TestMakefileRules(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)

    def _found(self) -> tuple[str | None, bool | None]:
        return (
            hooks.defined_in(str(self.root), "gone"),
            hooks.may_make(str(self.root), "gone"),
        )

    def test_the_text_tells_whether_there_is_a_rule(self) -> None:
        makefile = self.root / "Makefile"
        for text, rule in (
            ("gone:\n\ttrue\n", True),
            ("gone::\n\ttrue\n", True),
            ("other gone: base\n\ttrue\n", True),
            ("other \\\n  gone: base\n\ttrue\n", True),
            ("gone := x\n", False),
            ("gone ::= x\n", False),
            (".PHONY: gone\n", False),
            ("other: gone\n", False),
            ("begone:\n\ttrue\n", False),
            ("# gone: later\n", False),
            ("other:\n\techo gone : x\n", False),
        ):
            with self.subTest(text=text):
                makefile.write_text(text, encoding="utf-8")

                self.assertEqual(self._found(), ("Makefile" if rule else None, rule))

    def test_other_files_leave_it_open(self) -> None:
        makefile = self.root / "Makefile"
        for text in ("include more.mk\n", "-include more.mk\n", "sinclude more.mk\n"):
            with self.subTest(text=text):
                makefile.write_text(f"other:\n\ttrue\n{text}", encoding="utf-8")

                self.assertEqual(self._found(), (None, None))
        makefile.rename(self.root / "elsewhere")
        makefile.symlink_to(self.root / "elsewhere")
        self.assertEqual(self._found(), (None, None))

    def test_only_the_makefile_that_make_would_use_counts(self) -> None:
        self.assertEqual(self._found(), (None, False))
        (self.root / "Makefile").write_text("gone:\n\ttrue\n", encoding="utf-8")
        (self.root / "GNUmakefile").write_text("other:\n\ttrue\n", encoding="utf-8")

        self.assertIs(hooks.may_make(str(self.root), "gone"), False)


if __name__ == "__main__":
    unittest.main()
