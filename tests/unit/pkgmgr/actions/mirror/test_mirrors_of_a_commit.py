from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from pkgmgr.actions.mirror.io import (
    MIRRORS,
    MirrorsFileError,
    read_mirrors_at,
    read_mirrors_file,
)
from pkgmgr.core.git import run

ADDRESS = "ssh://git@example.com/me/proj.git"
AUTHOR = ("-c", "user.name=t", "-c", "user.email=t@example.com")


class MirrorsOfACommitTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = folder.name
        self.file = Path(self.repo, MIRRORS)
        run(["init", "-q"], cwd=self.repo)

    def _commit(self) -> str:
        """
        Returns:
            A commit with the file as it is now, which is gone afterwards.
        """
        run(["add", "-A"], cwd=self.repo)
        options = ("-c", "commit.gpgsign=false", *AUTHOR)
        message = ("--allow-empty", "-m", "change")
        run([*options, "commit", "-q", *message], cwd=self.repo)
        run(["rm", "-r", "-q", "--ignore-unmatch", MIRRORS], cwd=self.repo)
        return run(["rev-parse", "HEAD"], cwd=self.repo)

    def test_the_file_of_the_commit_counts_and_not_the_one_of_the_checkout(
        self,
    ) -> None:
        self.file.write_text(f"origin {ADDRESS}\n", encoding="utf-8")
        named = self._commit()
        without = self._commit()
        self.file.write_text("https://pypi.org/project/other/\n", encoding="utf-8")

        self.assertEqual(read_mirrors_at(self.repo, named), {"origin": ADDRESS})
        self.assertEqual(read_mirrors_at(self.repo, without), {})
        self.assertNotIn("origin", read_mirrors_file(self.repo))

    def test_what_is_refused_in_the_checkout_is_refused_in_a_commit(self) -> None:
        def link() -> None:
            self.file.symlink_to(os.devnull)

        def folder() -> None:
            self.file.mkdir()
            Path(self.file, "file").touch()

        def no_text() -> None:
            self.file.write_bytes(b"origin \xff\n")

        def same_name() -> None:
            self.file.write_text(f"a {ADDRESS}\na {ADDRESS}2\n", encoding="utf-8")

        for write in (link, no_text, same_name, folder):
            with self.subTest(write=write.__name__):
                write()
                with self.assertRaises(MirrorsFileError):
                    read_mirrors_file(self.repo)
                commit = self._commit()

                with self.assertRaises(MirrorsFileError):
                    read_mirrors_at(self.repo, commit)

    def test_a_commit_that_is_not_here_is_no_empty_file(self) -> None:
        with self.assertRaises(MirrorsFileError):
            read_mirrors_at(self.repo, "0" * 40)


if __name__ == "__main__":
    unittest.main()
