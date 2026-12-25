from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from pkgmgr.core.command.alias import generate_alias
from tests.support.programs import fake_programs
from tests.support.time_limit import time_limit


class GenerateAliasTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.bin_dir = scratch.name

    def _alias(self, repository: str, account: str, taken: set[str]) -> str:
        entry = {
            "provider": "github.com",
            "account": account,
            "repository": repository,
        }
        with time_limit(10):
            return generate_alias(entry, self.bin_dir, taken)

    def test_equally_named_repositories_get_different_short_aliases(self) -> None:
        for name in ("docker-volume-backup", "bcdfghjklmnp", "tool"):
            with self.subTest(name=name):
                taken: set[str] = set()
                for owner in ("kevin", "kde", "kernel", "kubernetes", "kodi"):
                    alias = self._alias(name, owner, taken)
                    self.assertNotIn(alias, taken)
                    self.assertLessEqual(len(alias), 12)
                    taken.add(alias)

    def test_the_alias_after_a_collision_depends_on_the_owner(self) -> None:
        name = "bcdfghjklmnp"
        first = self._alias(name, "kevin", set())
        second = self._alias(name, "kevin", {first})

        self.assertNotEqual(
            self._alias(name, "kde", {first, second}),
            self._alias(name, "kernel", {first, second}),
        )

    def test_many_taken_names_and_files_still_leave_a_free_alias(self) -> None:
        taken: set[str] = set()
        for _ in range(60):
            alias = self._alias("bcdfghjklmnp", "kevin", taken)
            self.assertNotIn(alias, taken)
            self.assertFalse(os.path.exists(os.path.join(self.bin_dir, alias)))
            if len(taken) % 2:
                Path(self.bin_dir, alias).touch()
            taken.add(alias)

        self.assertEqual(len(taken), 60)

    def test_a_program_on_the_path_keeps_its_name(self) -> None:
        fake_programs(self, {"ls": "", "mv": ""})

        for name, program in (("loose", "ls"), ("move", "mv")):
            with self.subTest(name=name):
                self.assertNotEqual(self._alias(name, "sam", set()), program)

    def test_an_entry_without_an_owner_gets_an_alias(self) -> None:
        taken = {self._alias("bcdfghjklmnp", "", set())}

        self.assertNotIn(self._alias("bcdfghjklmnp", "", taken), taken)


if __name__ == "__main__":
    unittest.main()
