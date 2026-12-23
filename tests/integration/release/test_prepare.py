from __future__ import annotations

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
        self._write({"CHANGELOG.md": "# Changelog\n\n## [1.4.0]\n\nOld\n"})
        git(self.repo, "add", "CHANGELOG.md")
        self.commit()

        code, out = self.prepare()

        self.assertEqual((code, self._staged()), (1, []), out)
        self.assertIn("git tag -a v1.4.0", out)

        git(self.repo, "tag", "-a", "-m", "Old", "v1.4.0", "HEAD")
        git(self.repo, "push", "-q", "origin", "v1.4.0")
        code, out = self.prepare()

        self.assertEqual(code, 0, out)
        self.assertIn("## [1.4.1]", self.changelog.read_text())

    def test_a_refused_text_leaves_no_version_behind(self) -> None:
        code, out = self.pkgmgr("release", "patch", "-m", "Fix \nmore", "--prepare")

        self.assertEqual((code, git(self.repo, "status", "--porcelain")), (1, ""), out)

        code, out = self.prepare()

        self.assertEqual(code, 0, out)
        self.assertIn("## [0.0.1]", self.changelog.read_text())

    def test_a_version_file_that_cannot_be_written_stops_all(self) -> None:
        self._write({"pyproject.toml": PYPROJECT.replace('"0.0.0"', "'0.0.0'")})
        git(self.repo, "add", "pyproject.toml")
        self.commit()

        code, out = self.prepare()

        self.assertEqual((code, git(self.repo, "status", "--porcelain")), (1, ""), out)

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

        code, out = self.prepare()

        self.assertEqual((code, git(self.repo, "status", "--porcelain")), (1, ""), out)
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

        code, out = self.prepare("--preview")

        self.assertEqual((code, git(self.repo, "status", "--porcelain")), (0, ""), out)
        self.assertIn("proj (0.0.1-1)", out)
        self.assertNotIn(clear_screen, out)


if __name__ == "__main__":
    unittest.main()
