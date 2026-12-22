from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.install.installers.nix import NixFlakeInstaller


class TestUpdatePreview(unittest.TestCase):
    def test_previewing_an_update_runs_nothing_and_does_not_fail(self) -> None:
        installer = NixFlakeInstaller()
        installer.supports = lambda _ctx: True
        ctx = SimpleNamespace(
            identifier="alpha",
            repo_dir="/repos/alpha",
            preview=True,
            quiet=True,
            force_update=True,
        )

        with patch("subprocess.run") as run:
            installer.run(ctx)

        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
