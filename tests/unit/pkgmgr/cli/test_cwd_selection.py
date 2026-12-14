import os
import tempfile
import unittest
from pathlib import Path

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import _select_repo_for_current_directory
from pkgmgr.cli.tools.paths import resolve_repository_path


class TestCurrentDirectorySelection(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.generated = self.root / "Repositories" / "github.com" / "acme" / "repo"
        self._cwd = os.getcwd()
        self.addCleanup(os.chdir, self._cwd)

    def _ctx(self, repositories: list[dict]) -> CLIContext:
        return CLIContext(
            config_merged={},
            repositories_base_dir=str(self.root / "Repositories"),
            all_repositories=repositories,
            binaries_dir=str(self.root / "bin"),
            user_config_path=str(self.root / "config.yml"),
        )

    def _select(self, cwd: Path, repositories: list[dict]) -> list[dict]:
        os.chdir(cwd)
        return _select_repo_for_current_directory(self._ctx(repositories))

    def test_path_key_neither_selects_nor_resolves_a_custom_directory(self) -> None:
        custom = self.root / "custom" / "repo"
        custom.mkdir(parents=True)
        self.generated.mkdir(parents=True)
        repo = {
            "provider": "github.com",
            "account": "acme",
            "repository": "repo",
            "path": str(custom),
        }

        self.assertEqual(self._select(custom, [repo]), [])
        self.assertEqual(self._select(self.generated, [repo]), [repo])
        self.assertEqual(
            resolve_repository_path(repo, self._ctx([repo])), str(self.generated)
        )

    def test_directory_selects_from_itself_and_below_and_resolves_to_it(self) -> None:
        directory = self.root / "dir"
        (directory / "src").mkdir(parents=True)
        repo = {
            "provider": "github.com",
            "account": "acme",
            "repository": "repo",
            "directory": str(directory),
        }

        self.assertEqual(self._select(directory / "src", [repo]), [repo])
        self.assertEqual(
            resolve_repository_path(repo, self._ctx([repo])), str(directory)
        )


if __name__ == "__main__":
    unittest.main()
