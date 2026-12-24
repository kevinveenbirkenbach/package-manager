from __future__ import annotations

import sys
import unittest

from tests.e2e._clones import clone_all_once
from tests.e2e._util import PROJECT_ROOT, run


class TestListCommands(unittest.TestCase):
    def test_every_selection_lists_pkgmgr(self) -> None:
        clone_all_once()
        for selection in (
            ["--all"],
            ["--all", "--description"],
            ["--string", "pkgmgr"],
        ):
            with self.subTest(selection):
                command = [sys.executable, "-m", "pkgmgr", "list", *selection]
                self.assertIn("package-manager", run(command, cwd=PROJECT_ROOT))


if __name__ == "__main__":
    unittest.main()
