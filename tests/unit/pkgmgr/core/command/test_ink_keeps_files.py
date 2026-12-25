from __future__ import annotations

import io
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from pkgmgr.core.command.ink import create_ink
from tests.support.git_sandbox import isolated_root

NOTES = "notes of the user"


class TestKeptFiles(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(isolated_root(self, {}))
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.program = self.root / "base" / "github.com" / "me" / "demo" / "main.sh"
        self.program.parent.mkdir(parents=True)
        self.program.write_text("#!/bin/sh\n", encoding="utf-8")

    def _link(self, preview: bool = False, **settings: str) -> tuple[str, str]:
        repo = {
            "provider": "github.com",
            "account": "me",
            "repository": "demo",
            "command": str(self.program),
            **settings,
        }
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            create_ink(
                repo,
                str(self.root / "base"),
                str(self.bin),
                [repo],
                quiet=True,
                preview=preview,
            )
        return out.getvalue(), err.getvalue()

    def _file(self, name: str) -> Path:
        place = self.bin / name
        place.write_text(NOTES, encoding="utf-8")
        return place

    def _kept(self, place: Path, said: str) -> None:
        self.assertFalse(place.is_symlink())
        self.assertEqual(place.read_text(encoding="utf-8"), NOTES)
        self.assertIn(str(place), said)
        self.assertIn("pkgmgr install demo", said)

    def test_a_file_at_the_place_of_the_link_stays_and_is_named(self) -> None:
        place = self._file("demo")

        self._kept(place, self._link()[1])

    def test_a_file_at_the_place_of_the_alias_stays_beside_the_link(self) -> None:
        place = self._file("d")

        self._kept(place, self._link(alias="d")[1])

        self.assertEqual((self.bin / "demo").readlink(), self.program)

    def test_no_alias_leads_to_a_file_of_the_user(self) -> None:
        self._file("demo")

        self._link(alias="d")

        self.assertFalse((self.bin / "d").is_symlink())

    def test_a_folder_at_the_place_of_the_link_stays_and_is_named(self) -> None:
        folder = self.bin / "demo"
        folder.mkdir()

        self.assertIn(str(folder), self._link()[1])
        self.assertTrue(folder.is_dir())

    def test_the_dry_run_announces_no_link_that_will_not_come(self) -> None:
        place = self._file("demo")

        said, warned = self._link(preview=True)

        self._kept(place, warned)
        self.assertEqual(said, "")

    def test_the_dry_run_names_a_file_at_the_place_of_the_alias(self) -> None:
        place = self._file("d")

        said, warned = self._link(preview=True, alias="d")

        self._kept(place, warned)
        self.assertIn(str(self.bin / "demo"), said)

    def test_a_link_that_is_the_command_itself_still_leads_to_the_program(self) -> None:
        link = self.bin / "demo"
        link.symlink_to(self.program)

        self._link(command=str(link))

        self.assertEqual(link.readlink(), self.program)

    def test_the_alias_comes_once_the_file_is_moved_away(self) -> None:
        place = self._file("d")
        self._link(alias="d")
        place.unlink()

        linked = str(self.bin / "demo")
        said = self._link(alias="d", command=linked, preview=True)[0]
        self.assertIn(str(place), said)
        self.assertFalse(place.is_symlink())

        self._link(alias="d", command=linked)
        self.assertEqual(place.resolve(), self.program)

    def test_a_later_install_names_the_file_at_the_alias_too(self) -> None:
        link = self.bin / "demo"
        link.symlink_to(self.program)

        self._kept(self._file("d"), self._link(alias="d", command=str(link))[1])

    def test_a_program_of_the_user_gets_no_alias(self) -> None:
        program = self._file("demo")

        self._link(alias="d", command=str(program))

        self.assertEqual(os.listdir(self.bin), ["demo"])

    def test_a_program_reached_through_a_linked_folder_is_not_in_the_way(self) -> None:
        program = self._file("demo")
        (self.root / "linked").symlink_to(self.bin)

        warned = self._link(command=str(self.root / "linked" / "demo"))[1]

        self.assertEqual((warned, program.is_symlink()), ("", False))

    def test_a_file_in_the_way_is_named_once(self) -> None:
        self._kept(self._file("demo"), self._link()[1])

        self.assertEqual(self._link()[1], "")

    def test_older_links_are_replaced_also_dangling_ones(self) -> None:
        for target in (self.root / "gone", self.root):
            for name in ("demo", "d"):
                (self.bin / name).unlink(missing_ok=True)
                (self.bin / name).symlink_to(target)

            self.assertEqual(self._link(alias="d")[1], "")

            self.assertEqual((self.bin / "demo").readlink(), self.program)
            self.assertEqual((self.bin / "d").resolve(), self.program)


if __name__ == "__main__":
    unittest.main()
