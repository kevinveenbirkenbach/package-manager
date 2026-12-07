import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.version import own


def _package_file(root: Path) -> str:
    package = root / "src" / "pkgmgr"
    package.mkdir(parents=True)
    init = package / "__init__.py"
    init.write_text("")
    return str(init)


class TestOwnVersion(unittest.TestCase):
    def test_source_tree_wins_over_stale_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "kpmx"\nversion = "7.8.9"\n'
            )
            with patch.object(own.metadata, "version", return_value="1.11.0"):
                self.assertEqual(own.own_version(_package_file(root)), "7.8.9")

    def test_installed_package_reads_its_distribution(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(
                own.metadata,
                "packages_distributions",
                return_value={"pkgmgr": ["kpmx"]},
            ),
            patch.object(
                own.metadata, "version", side_effect={"kpmx": "4.5.6"}.__getitem__
            ),
        ):
            self.assertEqual(own.own_version(_package_file(Path(tmp))), "4.5.6")

    def test_foreign_pyproject_above_the_package_reads_the_distribution(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(
                own.metadata,
                "packages_distributions",
                return_value={"pkgmgr": ["kpmx"]},
            ),
            patch.object(
                own.metadata, "version", side_effect={"kpmx": "4.5.6"}.__getitem__
            ),
        ):
            root = Path(tmp)
            (root / "pyproject.toml").write_text(
                '[project]\nname = "venv-host"\nversion = "0.0.1"\n'
            )
            self.assertEqual(own.own_version(_package_file(root)), "4.5.6")

    def test_no_source_names_a_version(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(own.metadata, "packages_distributions", return_value={}),
            self.assertRaises(LookupError),
        ):
            own.own_version(_package_file(Path(tmp)))


if __name__ == "__main__":
    unittest.main()
