import os
import tempfile
import unittest
from pathlib import Path

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import _select_repo_for_current_directory


class TestCurrentDirectorySelection(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self._cwd = os.getcwd()
        self.addCleanup(os.chdir, self._cwd)

    def _select(self, cwd: Path, repositories: list[dict]) -> list[dict]:
        ctx = CLIContext(
            config_merged={},
            repositories_base_dir=str(self.root / "Repositories"),
            all_repositories=repositories,
            binaries_dir=str(self.root / "bin"),
            user_config_path=str(self.root / "config.yml"),
        )
        os.chdir(cwd)
        return _select_repo_for_current_directory(ctx)

    def test_path_override_selects_from_its_directory_and_below(self) -> None:
        custom = self.root / "custom" / "repo"
        (custom / "src").mkdir(parents=True)
        repo = {
            "provider": "github.com",
            "account": "acme",
            "repository": "repo",
            "path": str(custom),
        }

        self.assertEqual(self._select(custom, [repo]), [repo])
        self.assertEqual(self._select(custom / "src", [repo]), [repo])

    def test_generated_path_does_not_select_a_path_override(self) -> None:
        generated = self.root / "Repositories" / "github.com" / "acme" / "repo"
        generated.mkdir(parents=True)
        repo = {
            "provider": "github.com",
            "account": "acme",
            "repository": "repo",
            "path": str(self.root / "custom"),
        }

        self.assertEqual(self._select(generated, [repo]), [])

    def test_directory_wins_over_path(self) -> None:
        directory = self.root / "dir"
        directory.mkdir()
        repo = {
            "provider": "github.com",
            "account": "acme",
            "repository": "repo",
            "directory": str(directory),
            "path": str(self.root / "elsewhere"),
        }

        self.assertEqual(self._select(directory, [repo]), [repo])

    def test_generated_path_selects_without_overrides(self) -> None:
        generated = self.root / "Repositories" / "github.com" / "acme" / "repo"
        generated.mkdir(parents=True)
        repo = {"provider": "github.com", "account": "acme", "repository": "repo"}

        self.assertEqual(self._select(generated, [repo]), [repo])


if __name__ == "__main__":
    unittest.main()
