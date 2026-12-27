from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from pkgmgr.actions.release.files.pyproject import update_module_version
from tests.integration.release._case import DYNAMIC, TAG, ReleaseCase, git

FIX = ("release", "patch", "-m", "Fix", "--force")
ESCAPE = "\x1b"
ODD = f"a{ESCAPE}[2J\nb.spec"


class InputsTests(ReleaseCase):
    def _commit_files(self, *names: str) -> str:
        """
        Args:
            names: files to commit.

        Returns:
            The tree of the new commit.
        """
        git(self.repo, "add", "--", *names)
        git(self.repo, "commit", "-q", "-S", "-m", "files")
        return git(self.repo, "rev-parse", "HEAD^{tree}")

    def _assert_stays(self, file: Path, *options: str) -> None:
        text, before = file.read_text(encoding="utf-8"), self.left_behind()

        code, out = self.pkgmgr(*FIX, *options)

        self.assertEqual(code, 1, out)
        self.assertIn("files that git tracks", out)
        self.assertEqual(file.read_text(encoding="utf-8"), text)
        self.assertEqual(self.left_behind(), before)
        self.assertEqual(self._tip(self.canonical, TAG), "")

    def _link(self, name: str, target: str) -> None:
        link = Path(self.repo, name)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.unlink(missing_ok=True)
        link.symlink_to(target)

    def test_a_link_leads_only_to_a_file_that_git_has(self) -> None:
        notes = Path(self.repo, "notes.md")
        notes.write_text("# Private\n", encoding="utf-8")
        self._link("CHANGELOG.md", "notes.md")
        tree = self._commit_files("CHANGELOG.md")

        for options in ((), ("--expect-tree", tree)):
            with self.subTest(options=options):
                self._assert_stays(notes, *options)

        self._commit_files("notes.md")
        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertIn("0.0.1", notes.read_text(encoding="utf-8"))

    def test_a_link_into_the_folder_of_git_is_not_followed(self) -> None:
        hook = self.hook("post-merge", "true")
        self._link("debian/changelog", "../.git/hooks/post-merge")
        self._commit_files("debian/changelog")

        self._assert_stays(hook)

    def test_a_link_that_leads_nowhere_makes_no_file(self) -> None:
        self._link("CHANGELOG.md", "missing.md")
        self._commit_files("CHANGELOG.md")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 1, out)
        self.assertFalse(Path(self.repo, "missing.md").exists())

    def test_the_module_of_the_version_is_one_that_git_has(self) -> None:
        Path(self.repo, "pyproject.toml").write_text(DYNAMIC, encoding="utf-8")
        module = Path(self.repo, "proj.py")
        module.write_text('__version__ = "0.0.0"\n', encoding="utf-8")
        self._commit_files("pyproject.toml")

        self._assert_stays(module)

        Path(self.repo, ".gitignore").write_text("proj.py\n", encoding="utf-8")
        self._commit_files(".gitignore")

        self._assert_stays(module)

    def test_an_ignored_file_with_a_plain_name_still_goes_on(self) -> None:
        Path(self.repo, ".gitignore").write_text("Cargo.lock\n", encoding="utf-8")
        package = '[package]\nname = "proj"\nversion = "0.0.0"\n'
        Path(self.repo, "Cargo.toml").write_text(package, encoding="utf-8")
        lock = package.replace("[package]", "[[package]]")
        Path(self.repo, "Cargo.lock").write_text(lock, encoding="utf-8")
        self._commit_files(".gitignore", "Cargo.toml")

        code, out = self.pkgmgr(*FIX)

        self.assertEqual(code, 0, out)
        self.assertNotIn("Cargo.lock", self.released_files())

    @unittest.skipIf(os.geteuid() == 0, "root may write every file")
    def test_a_refusal_keeps_a_name_on_one_line(self) -> None:
        closed = Path(self.root, "closed.spec")
        closed.write_text("Version: 0.0.0\n", encoding="utf-8")
        closed.chmod(0o400)
        for target, options in (("init.txt", ("--prepare",)), (str(closed), ())):
            with self.subTest(target=target):
                self._link(ODD, target)
                self._commit_files(ODD)

                code, out = self.pkgmgr("release", "patch", "-m", "Fix", *options)

                self.assertEqual(code, 1, out)
                self.assertIn("a\\x1b[2J\\nb.spec", out)
                self.assertNotIn(ESCAPE, out)

    def test_a_missing_literal_is_named_without_control_characters(self) -> None:
        with (
            tempfile.NamedTemporaryFile() as module,
            self.assertRaises(RuntimeError) as raised,
        ):
            update_module_version(module.name, f"v{ESCAPE}[2J", "0.0.1", True)

        self.assertNotIn(ESCAPE, str(raised.exception))


if __name__ == "__main__":
    unittest.main()
