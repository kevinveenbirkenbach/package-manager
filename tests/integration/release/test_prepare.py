from __future__ import annotations

import os
import unittest
from pathlib import Path

from tests.integration.release.case import DYNAMIC, PYPROJECT, PullRequestCase, git

CARGO = 'name = "proj"\nversion = "0.0.0"\n'


class PrepareTests(PullRequestCase):
    def setUp(self) -> None:
        super().setUp()
        self.changelog = Path(self.repo, "CHANGELOG.md")

    def _write(self, files: dict[str, str]) -> None:
        for name, text in files.items():
            Path(self.repo, name).write_text(text, encoding="utf-8")

    def _staged(self) -> list[str]:
        return git(self.repo, "diff", "--cached", "--name-only").split()

    def _refused_without_a_change(self) -> str:
        code, out = self.prepare()
        self.assertEqual((code, git(self.repo, "status", "--porcelain")), (1, ""), out)
        return out

    def test_the_version_is_staged_beside_the_change(self) -> None:
        self._write({"pyproject.toml": DYNAMIC, "proj.py": '__version__ = "0.0.0"\n'})
        git(self.repo, "add", "pyproject.toml", "proj.py")
        self.commit()
        head = git(self.repo, "rev-parse", "HEAD")
        self._write({"change.txt": "change", "init.txt": "not finished"})
        git(self.repo, "add", "change.txt")

        code, out = self.prepare()

        self.assertEqual(code, 0, out)
        self.assertEqual(self._staged(), ["CHANGELOG.md", "change.txt", "proj.py"])
        self.assertEqual(git(self.repo, "diff", "--name-only"), "init.txt")
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
        self.assert_not_released()

    def test_a_prepared_version_is_not_written_twice(self) -> None:
        self.assertEqual(self.prepare()[0], 0)
        written = self.changelog.read_text()

        code, out = self.prepare()

        self.assertEqual((code, self.changelog.read_text()), (1, written), out)
        self.assertIn("release --finish", out)

        git(self.repo, "tag", "-a", "-m", "only here", "v0.0.1", "HEAD")
        code, out = self.prepare()

        self.assertEqual((code, self.changelog.read_text()), (1, written), out)

    def test_a_version_released_without_a_tag_gets_one_first(self) -> None:
        git(self.canonical, "tag", "v2.0.0", self.init)
        self._write({"CHANGELOG.md": "# Changelog\n\n## [1.4.0]\n\nOld\n"})
        git(self.repo, "add", "CHANGELOG.md")
        self.commit()

        code, out = self.prepare()

        self.assertEqual((code, self._staged()), (1, []), out)
        for named in (f"git -C {self.repo} tag -a v1.4.0", "v2.0.0 is out already"):
            self.assertIn(named, out)

        git(self.repo, "tag", "-a", "-m", "Old", "v1.4.0", "HEAD")
        git(self.repo, "push", "-q", "origin", "v1.4.0")
        code, out = self.prepare()

        self.assertEqual(code, 0, out)
        self.assertIn("## [2.0.1]", self.changelog.read_text())

    def test_a_refused_text_leaves_no_version_behind(self) -> None:
        code, out = self.pkgmgr("release", "patch", "-m", "Fix \nmore", "--prepare")

        self.assertEqual((code, git(self.repo, "status", "--porcelain")), (1, ""), out)

        code, out = self.prepare()

        self.assertEqual(code, 0, out)
        self.assertIn("## [0.0.1]", self.changelog.read_text())

    def test_a_project_without_a_version_gets_no_changelog_entry(self) -> None:
        self._write({"pyproject.toml": '[project]\nname = "proj"\n'})
        git(self.repo, "add", "pyproject.toml")
        self.commit()

        self._refused_without_a_change()

    @unittest.skipIf(os.geteuid() == 0, "root writes into a read-only file")
    def test_a_closed_file_leaves_no_version_in_the_others(self) -> None:
        Path(self.repo, "pyproject.toml").chmod(0o400)

        self.assertIn("pyproject.toml", self._refused_without_a_change())

    def test_a_version_file_that_cannot_be_written_stops_all(self) -> None:
        self._write({"pyproject.toml": PYPROJECT.replace('"0.0.0"', "'0.0.0'")})
        git(self.repo, "add", "pyproject.toml")
        self.commit()

        self._refused_without_a_change()

    def test_a_link_is_not_staged_in_place_of_the_version(self) -> None:
        arch = Path(self.repo, "dist", "arch")
        arch.mkdir(parents=True)
        Path(arch, "PKGBUILD").write_text("pkgver=0.0.0\n", encoding="utf-8")
        self.changelog.rename(arch / "CHANGES.md")
        for link, target in (
            ("CHANGELOG.md", "dist/arch/CHANGES.md"),
            ("packaging", "dist"),
        ):
            Path(self.repo, link).symlink_to(target)
        git(self.repo, "add", "CHANGELOG.md", "dist", "packaging")
        self.commit()

        out = self._refused_without_a_change()

        for name in ("CHANGELOG.md", "packaging/arch/PKGBUILD"):
            self.assertIn(name, out)

    def test_a_link_that_leads_nowhere_is_not_followed(self) -> None:
        self.changelog.unlink()
        self.changelog.symlink_to("missing.md")
        git(self.repo, "add", "CHANGELOG.md")
        self.commit()

        code, out = self.prepare()

        self.assertEqual((code, git(self.repo, "status", "--porcelain")), (1, ""), out)
        self.assertIn("lead to these: CHANGELOG.md", out)

    def test_a_deleted_changelog_is_not_written_anew(self) -> None:
        self.changelog.unlink()

        code, out = self.prepare()

        self.assertEqual((code, self._staged()), (1, []), out)
        self.assertFalse(self.changelog.exists())

        git(self.repo, "rm", "-q", "CHANGELOG.md")
        code, out = self.prepare()

        self.assertEqual(code, 0, out)
        self.assertIn("## [0.0.1]", self.changelog.read_text())

    def test_a_deleted_file_with_the_version_is_noticed(self) -> None:
        spec = "Name: proj\nVersion: 0.0.0\nRelease: 1\n%changelog\n"
        pkgbuild = "pkgver=0.0.0\npkgrel=1\n"
        files = {
            "pyproject.toml": f'{DYNAMIC}[tool.setuptools.package-dir]\n"" = "."\n',
            "proj.py": '__version__ = "0.0.0"\n',
            "PKGBUILD": pkgbuild,
            "packaging/arch/PKGBUILD": pkgbuild,
            "proj.spec": spec,
            "packaging/fedora/proj.spec": spec,
            "debian/changelog": "proj (0.0.0-1) unstable; urgency=medium\n",
            "debian/control": "Package: proj\n",
        }
        for folder in ("debian", "packaging/arch", "packaging/fedora"):
            Path(self.repo, folder).mkdir(parents=True)
        self._write(files)
        git(self.repo, "add", *files)
        self.commit()
        unused = ("PKGBUILD", "proj.spec")
        for name in sorted(files.keys() - {"pyproject.toml", *unused}):
            with self.subTest(name=name):
                Path(self.repo, name).unlink()

                code, out = self.prepare()

                self.assertEqual((code, self._staged()), (1, []), out)
                self.assertIn(f"\n{name}\n", out)
                git(self.repo, "restore", name)

        for name in unused:
            Path(self.repo, name).unlink()

        self.assertEqual(self.prepare()[0], 0)

    def test_a_file_name_is_no_pattern_that_hides_others(self) -> None:
        self._write({":!*.spec": "Version: 0.0.0\n"})
        git(self.repo, "--literal-pathspecs", "add", ":!*.spec")
        self.commit()
        Path(self.repo, ":!*.spec").unlink()

        code, out = self.prepare()

        self.assertEqual((code, self._staged()), (1, []), out)
        self.assertIn("\n:!*.spec\n", out)

    def test_unfinished_edits_are_not_staged(self) -> None:
        self._write({"pyproject.toml": f"{PYPROJECT}keywords = []\n"})

        code, out = self.prepare()

        self.assertEqual((code, self._staged()), (1, []), out)
        self.assertIn("pyproject.toml", out)

        git(self.repo, "add", "pyproject.toml")
        code, out = self.prepare()

        staged = ["CHANGELOG.md", "pyproject.toml"]
        self.assertEqual((code, self._staged()), (0, staged), out)

    def test_a_lock_file_that_git_ignores_stays_out(self) -> None:
        self._write(
            {
                ".gitignore": "Cargo.lock\n",
                "Cargo.toml": f"[package]\n{CARGO}",
                "Cargo.lock": f"[[package]]\n{CARGO}",
            }
        )
        git(self.repo, "add", ".gitignore", "Cargo.toml")
        self.commit()

        code, out = self.prepare()

        staged = ["CHANGELOG.md", "Cargo.toml", "pyproject.toml"]
        self.assertEqual((code, self._staged()), (0, staged), out)

    def test_a_preview_changes_nothing(self) -> None:
        clear_screen = "\x1b[2J"
        debian = Path(self.repo, "debian")
        debian.mkdir()
        self._write(
            {
                "debian/control": f"Package: {clear_screen}proj\n",
                "debian/changelog": "proj (0.0.0-1) unstable; urgency=medium\n",
            }
        )
        git(self.repo, "add", "debian")
        self.commit()
        git(self.repo, "tag", "-a", "-m", "only here", "v9.0.0", self.init)

        code, out = self.prepare("--preview")

        self.assertEqual((code, git(self.repo, "status", "--porcelain")), (0, ""), out)
        self.assertIn("proj (0.0.1-1)", out)
        self.assertNotIn(clear_screen, out)


if __name__ == "__main__":
    unittest.main()
