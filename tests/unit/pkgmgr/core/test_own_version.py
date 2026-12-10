from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.version import own


def _installed(name: str) -> str:
    if name != "kpmx":
        raise own.metadata.PackageNotFoundError(name)
    return "4.5.6"


def _not_installed(name: str) -> str:
    raise own.metadata.PackageNotFoundError(name)


def _own_version(pyproject: str | None, installed) -> str:
    """
    Args:
        pyproject: the text of a pyproject.toml above the package, or None
            for none.
        installed: stands in for importlib.metadata.version.

    Returns:
        What own_version reports for a pkgmgr package laid out that way.
    """
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(own.metadata, "version", side_effect=installed),
    ):
        root = Path(tmp)
        if pyproject is not None:
            (root / "pyproject.toml").write_text(pyproject)
        package = root / "src" / "pkgmgr"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        return own.own_version(str(package / "__init__.py"))


class TestOwnVersion(unittest.TestCase):
    def test_source_tree_wins_over_stale_metadata(self):
        pyproject = '[project]\nname = "kpmx"\nversion = "7.8.9"\n'
        self.assertEqual(_own_version(pyproject, _installed), "7.8.9")

    def test_installed_package_reads_its_distribution(self):
        self.assertEqual(_own_version(None, _installed), "4.5.6")

    def test_foreign_pyproject_above_the_package_reads_the_distribution(self):
        pyproject = '[project]\nname = "venv-host"\nversion = "0.0.1"\n'
        self.assertEqual(_own_version(pyproject, _installed), "4.5.6")

    def test_no_source_names_a_version(self):
        with self.assertRaises(LookupError):
            _own_version(None, _not_installed)


if __name__ == "__main__":
    unittest.main()
