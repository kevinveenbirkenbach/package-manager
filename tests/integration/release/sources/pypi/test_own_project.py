from __future__ import annotations

import unittest
from pathlib import Path

from tests.integration.release._case import PYPI, PYPROJECT, TAG, ReleaseCase, git

OTHER = "https://pypi.org/project/other/"
RELEASE = ("release", "patch", "-m", "Fix", "--force")
SAID = "MIRRORS names the PyPI project other, and pyproject.toml proj."


class OwnProjectTests(ReleaseCase):
    def setUp(self) -> None:
        super().setUp()
        Path(self.repo, "MIRRORS").write_text(f"pypi {OTHER}\n", encoding="utf-8")
        git(self.repo, "commit", "-q", "-S", "-a", "-m", "another project")

    def test_a_package_of_another_project_stops_before_the_first_change(self) -> None:
        before = self.left_behind()
        for option in ("--close", "--prepare", "--preview"):
            with self.subTest(option=option):
                code, out = self.pkgmgr(*RELEASE, option)

                self.assertEqual((code, self.left_behind()), (1, before), out)
                self.assertIn(SAID, out)
                self.assertEqual(self._tip(self.canonical, TAG), "")

    def _is_behind_by(self, mirrors: str) -> None:
        """
        Args:
            mirrors: the text of the MIRRORS file that only origin has.
        """
        git(self.repo, "push", "-q", "origin", "feat")
        Path(self.repo, "MIRRORS").write_text(mirrors, encoding="utf-8")
        git(self.repo, "commit", "-q", "-S", "-a", "-m", "from somebody else")
        git(self.repo, "push", "-q", "origin", "feat")
        git(self.repo, "reset", "-q", "--hard", "HEAD~1")

    def test_what_origin_corrected_meanwhile_lets_the_release_go_on(self) -> None:
        self._is_behind_by(f"pypi {PYPI}\n")

        code, out = self.pkgmgr(*RELEASE)

        self.assertEqual((code, self.uploads), (0, ["feat"]), out)

    def test_what_origin_broke_meanwhile_stops_before_the_tag(self) -> None:
        git(self.repo, "reset", "-q", "--hard", "HEAD~1")
        self._is_behind_by(f"pypi {OTHER}\n")

        code, out = self.pkgmgr(*RELEASE)

        self.assertEqual((code, self.uploads), (1, []), out)
        self.assertIn(SAID, out)
        self.assertEqual(git(self.repo, "tag"), "")
        self.assertEqual(self._tip(self.canonical, TAG), "")

    def test_prepare_compares_the_files_that_are_staged_with_it(self) -> None:
        project = Path(self.repo, "pyproject.toml")
        for name, expected in (("third", 1), ("other", 0)):
            with self.subTest(name=name):
                text = PYPROJECT.replace('"proj"', f'"{name}"')
                project.write_text(text, encoding="utf-8")
                git(self.repo, "add", "pyproject.toml")

                code, out = self.pkgmgr(*RELEASE, "--prepare")

                self.assertEqual(code, expected, out)

    def test_a_version_that_is_tagged_already_still_goes_on(self) -> None:
        code, out = self.pkgmgr(*RELEASE, "--no-publish")
        self.assertEqual((code, self.uploads), (0, []), out)

        code, out = self.pkgmgr("release", "--retry", "--force")

        self.assertEqual((code, self.uploads), (0, ["feat"]), out)
        self.assertNotIn(SAID, out)


if __name__ == "__main__":
    unittest.main()
