from __future__ import annotations

import sys
import unittest

from tests.e2e._clones import clone_all_once
from tests.e2e._util import PROJECT_ROOT, run


class TestProxyCommands(unittest.TestCase):
    def test_a_previewed_pull_names_git_and_the_clone(self) -> None:
        clone_all_once()
        pull = [sys.executable, "-m", "pkgmgr", "pull", "--preview"]
        for selection in (["pkgmgr"], ["--string", "pkgmgr"]):
            with self.subTest(selection):
                printed = run([*pull, *selection], cwd=PROJECT_ROOT)
                self.assertRegex(printed, r"\[PREVIEW\].*package-manager.*git pull")


if __name__ == "__main__":
    unittest.main()
