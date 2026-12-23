import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.command.ink import create_ink


class TestCreateInk(unittest.TestCase):
    @patch("pkgmgr.core.command.ink.resolve_repo_dir")
    @patch("pkgmgr.core.command.ink.get_repo_identifier")
    def test_self_referential_command_skips_symlink(
        self,
        mock_get_repo_identifier,
        mock_get_repo_dir,
    ):
        """
        If the resolved command path is identical to the final link target,
        create_ink() must NOT replace it with a self-referential symlink.

        This simulates the situation where the command already lives at
        ~/.local/bin/<identifier> and we would otherwise create a symlink
        pointing to itself.
        """
        mock_get_repo_identifier.return_value = "package-manager"
        mock_get_repo_dir.return_value = "/fake/repo"

        with tempfile.TemporaryDirectory() as bin_dir:
            # Simulate an existing real binary at the final link location.
            command_path = os.path.join(bin_dir, "package-manager")
            with open(command_path, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\necho package-manager\n")

            # Sanity check: not a symlink yet.
            self.assertTrue(os.path.exists(command_path))
            self.assertFalse(os.path.islink(command_path))

            repo = {"command": command_path}

            # This must NOT turn the file into a self-referential symlink.
            create_ink(
                repo=repo,
                repositories_base_dir="/fake/base",
                bin_dir=bin_dir,
                all_repos=[],
                quiet=True,
                preview=False,
            )

            # After create_ink(), the file must still exist and must not be a symlink.
            self.assertTrue(os.path.exists(command_path))
            self.assertFalse(
                os.path.islink(command_path),
                "create_ink() must not create a self-referential symlink "
                "when command == link_path",
            )

    @patch("pkgmgr.core.command.ink.resolve_repo_dir")
    @patch("pkgmgr.core.command.ink.get_repo_identifier")
    def test_create_symlink_for_normal_command(
        self,
        mock_get_repo_identifier,
        mock_get_repo_dir,
    ):
        """
        In the normal case (command path != link target), create_ink()
        must create a symlink in bin_dir pointing to the given command,
        and optionally an alias symlink when repo['alias'] is set.
        """
        mock_get_repo_identifier.return_value = "mytool"

        with (
            tempfile.TemporaryDirectory() as repo_dir,
            tempfile.TemporaryDirectory() as bin_dir,
        ):
            mock_get_repo_dir.return_value = repo_dir

            # Create a fake executable inside the repository.
            command_path = os.path.join(repo_dir, "main.sh")
            with open(command_path, "w", encoding="utf-8") as f:
                f.write("#!/bin/sh\necho mytool\n")
            os.chmod(command_path, 0o700)

            repo = {
                "command": command_path,
                "alias": "mt",
            }

            create_ink(
                repo=repo,
                repositories_base_dir="/fake/base",
                bin_dir=bin_dir,
                all_repos=[],
                quiet=True,
                preview=False,
            )

            link_path = os.path.join(bin_dir, "mytool")
            alias_path = os.path.join(bin_dir, "mt")

            # Main link must exist and point to the command.
            self.assertTrue(os.path.islink(link_path))
            self.assertEqual(os.readlink(link_path), command_path)

            # Alias must exist and point to the main link.
            self.assertTrue(os.path.islink(alias_path))
            self.assertEqual(os.readlink(alias_path), link_path)


class CreateInkForSharedNamesTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.bin_dir = self.root / "bin"
        self.bin_dir.mkdir()
        self.command = self.root / "tool.sh"
        self.command.write_text("#!/bin/sh\necho tool\n", encoding="utf-8")
        self.project = self._entry("project")
        self.fork = self._entry("fork")

    def _entry(self, account: str) -> dict[str, str]:
        return {
            "provider": "github.com",
            "account": account,
            "repository": "tool",
            "command": str(self.command),
        }

    def _link(self, entry: dict[str, str], *others: dict[str, str]) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            create_ink(entry, str(self.root), str(self.bin_dir), [entry, *others])
        return out.getvalue()

    def _links(self) -> dict[str, str]:
        return {path.name: os.path.realpath(path) for path in self.bin_dir.iterdir()}

    def test_a_shared_name_is_linked_under_the_alias(self) -> None:
        self.project["alias"] = "tl"

        self._link(self.project, self.fork)

        self.assertEqual(self._links(), {"tl": str(self.command.resolve())})

    def test_a_shared_name_without_an_alias_asks_for_one_and_links_nothing(
        self,
    ) -> None:
        out = self._link(self.project, self.fork)

        self.assertIn("alias", out)
        self.assertEqual(self._links(), {})

    def test_the_alias_link_stays_usable_once_the_name_is_unique_again(self) -> None:
        self.project["alias"] = "tl"
        self._link(self.project, self.fork)
        self.project["command"] = str(self.bin_dir / "tl")

        self._link(self.project)

        target = str(self.command.resolve())
        self.assertEqual(self._links(), {"tl": target, "tool": target})

    def test_a_program_that_lives_at_the_alias_path_is_kept(self) -> None:
        program = self.bin_dir / "tl"
        program.write_text("#!/bin/sh\necho installed\n", encoding="utf-8")
        self.project.update(alias="tl", command=str(program))

        self._link(self.project)

        self.assertFalse(program.is_symlink())
        self.assertEqual(self._links()["tool"], str(program.resolve()))

    def test_only_a_command_inside_the_repository_becomes_executable(self) -> None:
        inside, outside = self.root / "tool" / "main.sh", self.root / "tool-data"
        inside.parent.mkdir()
        (self.root / "tool" / "main.py").symlink_to(outside)
        for file in (inside, outside):
            file.write_text("#!/bin/sh\n", encoding="utf-8")
            file.chmod(0o644)

        for name in ("main.sh", "main.py"):
            self.project.update(
                directory=str(inside.parent), command=str(inside.parent / name)
            )
            self._link(self.project)

        modes = [file.stat().st_mode & 0o777 for file in (inside, outside)]
        self.assertEqual(modes, [0o700, 0o644])


if __name__ == "__main__":
    unittest.main()
