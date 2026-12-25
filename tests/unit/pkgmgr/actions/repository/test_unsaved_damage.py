from __future__ import annotations

import errno
import os
import tempfile
import unittest
from unittest.mock import patch

from pkgmgr.actions.repository.guards.damage import damage, missing
from tests.integration.repository.test_repository_delete import write


class TestMissing(unittest.TestCase):
    def test_only_a_place_that_is_surely_empty_is_missing(self) -> None:
        for code, expected in (
            (errno.ENOENT, True),
            (errno.ENOTDIR, True),
            (errno.EACCES, False),
            (errno.ENOTCONN, False),
        ):
            with (
                self.subTest(code=errno.errorcode[code]),
                patch("os.lstat", side_effect=OSError(code, os.strerror(code))),
            ):
                self.assertIs(missing("/work/demo"), expected)
        self.assertIs(missing(os.path.dirname(__file__)), False)


class TestDamage(unittest.TestCase):
    def test_a_repository_that_keeps_its_branches_in_a_table(self) -> None:
        with tempfile.TemporaryDirectory() as common:
            write(common, "refs/heads", "this repository uses the reftable format\n")
            self.assertEqual(damage(common, []), [])
            write(common, "refs/notes/x", "")
            texts = [loss.text for loss in damage(common, [])]
        self.assertEqual(texts, ["git cannot read refs/notes/x"])


if __name__ == "__main__":
    unittest.main()
