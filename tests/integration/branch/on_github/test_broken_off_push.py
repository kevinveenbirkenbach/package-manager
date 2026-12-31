from __future__ import annotations

import shutil
import unittest
from pathlib import Path

from tests.integration.release._case import ReleaseCase, git

BREAKS_OFF = Path(__file__).with_name("breaks_off.sh")


class BrokenOffPushTests(ReleaseCase):
    def test_a_server_that_breaks_off_after_the_merge_is_no_other_one(self) -> None:
        git(self.repo, "config", "--unset-all", "remote.origin.pushurl")
        git(self.repo, "config", "remote.origin.url", self.canonical)
        hook = Path(self.canonical, "hooks", "post-receive")
        hook.parent.mkdir(exist_ok=True)
        shutil.copy(BREAKS_OFF, hook)

        code, out = self.pkgmgr("branch", "close", "feat", "--force")

        merged = git(self.repo, "rev-parse", "refs/heads/main")
        self.assertEqual((code, self._tip(self.canonical)), (1, merged), out)
        self.assertNotIn("reset", out)
        self.assertNotIn("nother", out)

        hook.unlink()
        code, out = self.pkgmgr("branch", "close", "feat", "--force")

        left = self._tip(self.canonical, "refs/heads/feat")
        self.assertEqual((code, left), (0, ""), out)


if __name__ == "__main__":
    unittest.main()
