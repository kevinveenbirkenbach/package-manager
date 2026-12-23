from __future__ import annotations

import os
import tempfile
import unittest

from pkgmgr.actions.release.versioning import (
    bump_semver,
    determine_current_version,
)
from pkgmgr.core.version.semver import SemVer


class TestDetermineCurrentVersion(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = self._tmp.name

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _write(self, name: str, content: str) -> None:
        with open(os.path.join(self.repo, name), "w", encoding="utf-8") as f:
            f.write(content)

    def test_determine_current_version_no_tags_returns_zero(self) -> None:
        self.assertEqual(determine_current_version(self.repo, []), SemVer(0, 0, 0))

    def test_determine_current_version_uses_latest_semver_tag(self) -> None:
        ver = determine_current_version(self.repo, ["v0.1.0", "v1.2.3", "latest"])

        self.assertEqual(ver, SemVer(1, 2, 3))

    def test_lagging_cargo_version_does_not_lower_the_base(self) -> None:
        self._write("Cargo.toml", '[package]\nname = "x"\nversion = "0.1.0"\n')
        self._write("CHANGELOG.md", "# Changelog\n\n## [0.3.0] - 2026-10-30\n")

        ver = determine_current_version(self.repo, ["v0.3.0"])

        self.assertEqual(ver, SemVer(0, 3, 0))

    def test_file_ahead_of_the_tag_raises_the_base(self) -> None:
        self._write("pyproject.toml", '[project]\nname = "x"\nversion = "1.4.0"\n')
        self._write(
            "CHANGELOG.md",
            "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-10-01\n",
        )

        ver = determine_current_version(self.repo, ["v1.0.0"])

        self.assertEqual(ver, SemVer(1, 4, 0))


class TestBumpSemVer(unittest.TestCase):
    def test_bump_semver_major(self) -> None:
        base = SemVer(1, 2, 3)
        bumped = bump_semver(base, "major")
        self.assertEqual((bumped.major, bumped.minor, bumped.patch), (2, 0, 0))

    def test_bump_semver_minor(self) -> None:
        base = SemVer(1, 2, 3)
        bumped = bump_semver(base, "minor")
        self.assertEqual((bumped.major, bumped.minor, bumped.patch), (1, 3, 0))

    def test_bump_semver_patch(self) -> None:
        base = SemVer(1, 2, 3)
        bumped = bump_semver(base, "patch")
        self.assertEqual((bumped.major, bumped.minor, bumped.patch), (1, 2, 4))

    def test_bump_semver_invalid_type_raises(self) -> None:
        base = SemVer(1, 2, 3)
        with self.assertRaises(ValueError):
            bump_semver(base, "invalid-type")


if __name__ == "__main__":
    unittest.main()
