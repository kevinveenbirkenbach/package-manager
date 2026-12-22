from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.release.options import ReleaseOptions
from pkgmgr.actions.release.workflow import release
from pkgmgr.core.version.semver import SemVer

WORKFLOW = "pkgmgr.actions.release.workflow"
OWN = """    packages.default = buildPythonApplication {
      pname = "tool";
      version = "1.2.3";
    };
"""
PINNED = """    dependency = buildPythonPackage {
      pname = "dependency";
      version = "0.5.0";
    };
"""


class TestFlakeVersion(unittest.TestCase):
    def _released(self, flake: str) -> str:
        """
        Args:
          flake: the flake.nix of a project at version 1.2.3.

        Returns:
          The flake.nix after a patch release.
        """
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "pyproject.toml").write_text(
                '[project]\nname = "tool"\nversion = "1.2.3"\n'
            )
            Path(tmp, "flake.nix").write_text(flake)
            options = ReleaseOptions(
                pyproject_path=str(Path(tmp, "pyproject.toml")),
                changelog_path=str(Path(tmp, "CHANGELOG.md")),
                message="- a change",
                force=True,
                expect_tree=None,
            )
            with (
                patch(f"{WORKFLOW}.get_current_branch", return_value="main"),
                patch(f"{WORKFLOW}.refuse_unsafe_config"),
                patch(f"{WORKFLOW}.ensure_clean_and_synced"),
                patch(
                    f"{WORKFLOW}.determine_current_version",
                    return_value=SemVer(1, 2, 3),
                ),
                patch(f"{WORKFLOW}._commit_tag_push"),
                patch(f"{WORKFLOW}._move_latest"),
                patch(
                    "pkgmgr.actions.release.files.changelog_lint.shutil.which",
                    return_value=None,
                ),
                redirect_stdout(io.StringIO()),
            ):
                release(options)
            return Path(tmp, "flake.nix").read_text()

    def test_a_dependency_pinned_below_the_package_keeps_its_version(self) -> None:
        flake = "{\n" + OWN + PINNED + "}\n"

        self.assertEqual(
            self._released(flake),
            flake.replace('version = "1.2.3"', 'version = "1.2.4"'),
        )

    def test_a_dependency_pinned_above_the_package_keeps_its_version(self) -> None:
        flake = "{\n" + PINNED + OWN + "}\n"

        self.assertEqual(
            self._released(flake),
            flake.replace('version = "1.2.3"', 'version = "1.2.4"'),
        )

    def test_a_flake_that_fell_behind_is_bumped_too(self) -> None:
        flake = "{\n" + OWN.replace("1.2.3", "1.2.2") + "}\n"

        self.assertEqual(
            self._released(flake),
            flake.replace('version = "1.2.2"', 'version = "1.2.4"'),
        )


if __name__ == "__main__":
    unittest.main()
