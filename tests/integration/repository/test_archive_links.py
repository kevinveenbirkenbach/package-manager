from __future__ import annotations

import os
import unittest
from pathlib import Path

from pkgmgr.cli.context import CLIContext
from tests.support.cli import run_cli
from tests.support.git_sandbox import git, isolated_root

INDEX = "# Specs\n\n## Archive\n"


class TestArchiveLinks(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(isolated_root(self, {}))
        self.repo = self.root / "repo"
        self.repo.mkdir()
        git(str(self.repo), "init")
        os.chdir(self.repo)

    def _specs(self, directory: Path) -> Path:
        directory.mkdir(parents=True)
        (directory / "README.md").write_text(INDEX)
        spec = directory / "001-done.md"
        spec.write_text("# Done $(command)\n\n- [x] ok\n")
        return spec

    def _archive(self, *argv: str) -> tuple[int, str, str]:
        ctx = CLIContext({}, str(self.root), [], str(self.root / "bin"), "")
        return run_cli(["archive", *argv], ctx)

    def _assert_refused(self, spec: Path, index: Path, *argv: str) -> None:
        for dry_run in ([], ["--dry-run"]):
            code, _, err = self._archive(*argv, *dry_run)
            self.assertEqual((code, bool(err)), (1, True))
            self.assertEqual((spec.exists(), index.read_text()), (True, INDEX))

    def test_a_done_spec_goes_into_the_index_and_keeps_its_mode(self) -> None:
        spec = self._specs(self.repo / "docs" / "requirements")
        index = spec.with_name("README.md")
        index.chmod(0o640)
        self.assertEqual(self._archive()[0], 0)
        self.assertFalse(spec.exists())
        self.assertIn("- Done", index.read_text())
        self.assertEqual(index.stat().st_mode & 0o777, 0o640)

    def test_a_linked_index_is_written_only_when_named(self) -> None:
        spec = self._specs(self.repo / "docs" / "requirements")
        victim = self.root / "home" / ".bashrc"
        victim.write_text(INDEX)
        link = spec.with_name("README.md")
        link.unlink()
        link.symlink_to(victim)
        self._assert_refused(spec, victim)
        self.assertEqual(self._archive("--readme", str(link))[0], 0)
        self.assertTrue(link.is_symlink())
        self.assertIn("- Done", victim.read_text())

    def test_a_linked_directory_or_parent_is_refused(self) -> None:
        for place in (self.repo / "inside", self.root / "outside"):
            spec = self._specs(place / "requirements")
            (self.repo / f"direct-{place.name}").symlink_to(spec.parent)
            (self.repo / f"parent-{place.name}").symlink_to(place)
            for path in (f"direct-{place.name}", f"parent-{place.name}/requirements"):
                with self.subTest(path):
                    self._assert_refused(spec, spec.with_name("README.md"), path)

    def test_a_directory_outside_the_repository_is_refused(self) -> None:
        spec = self._specs(self.root / "outside")
        index = spec.with_name("README.md")
        for path in (str(spec.parent), os.path.join("..", "outside")):
            with self.subTest(path):
                self._assert_refused(spec, index, path)
                self._assert_refused(spec, index, path, "--readme", str(index))
        os.chdir(self.root)
        self._assert_refused(spec, index, "outside")

    def test_a_link_above_the_repository_does_not_matter(self) -> None:
        spec = self._specs(self.repo / "docs" / "requirements")
        (self.root / "alias").symlink_to(self.root)
        code, _, _ = self._archive(
            str(self.root / "alias" / "repo" / "docs/requirements")
        )
        self.assertEqual((code, spec.exists()), (0, False))


if __name__ == "__main__":
    unittest.main()
