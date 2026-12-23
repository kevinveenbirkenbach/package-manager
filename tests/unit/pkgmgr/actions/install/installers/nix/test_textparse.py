from __future__ import annotations

import unittest

from pkgmgr.actions.install.installers.nix.textparse import conflicting_store_paths

from ._fakes import CONFLICT, UPGRADE_CONFLICT

OLD = "/nix/store/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-tool-1"
NEW = "/nix/store/bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb-tool-2"


class TestConflictReport(unittest.TestCase):
    def test_the_packages_of_a_conflict_are_read(self) -> None:
        for words in (CONFLICT, UPGRADE_CONFLICT):
            with self.subTest(words=words):
                report = words.format(old=OLD, new=NEW, name="tool")

                self.assertEqual(conflicting_store_paths(report), [OLD, NEW])

    def test_another_error_names_no_package(self) -> None:
        self.assertEqual(conflicting_store_paths(f"error: {OLD}/bin/x failed"), [])
